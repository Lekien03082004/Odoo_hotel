from odoo import models, fields, api
from datetime import timedelta
from odoo.exceptions import UserError, ValidationError

class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    is_room_charge = fields.Boolean(string="Là tiền phòng", default=False, copy=False)
    service_id = fields.Many2one('hotel.service', string='Dịch vụ', copy=False)
    is_per_night = fields.Boolean(string='Tính theo đêm', related='service_id.is_per_night', readonly=True)

    @api.onchange('service_id')
    def _onchange_service_id(self):
        """Khi chọn dịch vụ, tự động điền sản phẩm và giá"""
        if self.service_id:
            product = self.service_id.product_id
            if product:
                self.product_id = product
                self.product_uom = product.uom_id
                self.price_unit = product.list_price or self.service_id.price
                self.name = self.service_id.name or product.name


class HotelFolio(models.Model):
    _inherit = 'sale.order'

    is_folio = fields.Boolean(string='Là hồ sơ khách sạn', default=True)

    # loyalty fields removed
    room_id = fields.Many2one('hotel.room', string='Phòng')
    checkin_date = fields.Datetime(string='Ngày nhận phòng')
    checkout_date = fields.Datetime(string='Ngày trả phòng')
    payment_timing = fields.Selection([
        ('prepaid', 'Thanh toán trước'),
        ('postpaid', 'Thanh toán khi trả phòng')
    ], string='Hình thức thanh toán', default='postpaid', required=True)
    deposit_amount = fields.Float(string='Số tiền cọc')
    deposit_paid = fields.Boolean(string='Đã thanh toán cọc', default=False, copy=False)

    quick_service_id = fields.Many2one('hotel.service', string='Dịch vụ')
    quick_service_qty = fields.Integer(string='Số lượng', default=1)
    quick_service_price = fields.Float(string='Giá', compute='_compute_quick_service_price', readonly=True, store=True)

    # loyalty fields removed
    @api.depends('quick_service_id')
    def _compute_quick_service_price(self):
        for rec in self:
            if rec.quick_service_id:
                rec.quick_service_price = rec.quick_service_id.price  # ← SỬA thành .price
            else:
                rec.quick_service_price = 0.0
                
    hotel_revenue = fields.Monetary(
        string='Doanh thu thực tế',
        compute='_compute_hotel_revenue',
        store=True,
        currency_field='currency_id',
        help='Doanh thu chỉ được ghi nhận khi khách đã trả cọc hoặc đã thanh toán hóa đơn.'
    )

    @api.depends(
        'state', 'is_folio', 'amount_total',
        'deposit_paid', 'deposit_amount',
        'invoice_ids.state', 'invoice_ids.payment_state', 'invoice_ids.amount_total'
    )
    def _compute_hotel_revenue(self):
        """
        Hàm tính Doanh thu thực tế.
        Được gọi tự động (compute) khi Hóa đơn thay đổi trạng thái thanh toán hoặc tiền cọc.
        """
        for rec in self:
            revenue = 0.0
            if rec.is_folio and rec.state in ['sale', 'done']:
                # 1. Nếu khách đã đóng cọc thì cộng tiền cọc vào doanh thu
                if rec.deposit_paid:
                    revenue += rec.deposit_amount

                # 2. Lọc ra các hóa đơn (Invoice) đã vào sổ (posted) và đã thu tiền (paid / in_payment)
                paid_invoices = rec.invoice_ids.filtered(
                    lambda m: m.state == 'posted' and m.payment_state in ('paid', 'in_payment')
                )
                if paid_invoices:
                    invoice_revenue = sum(paid_invoices.mapped('amount_total'))
                    # Nếu đã cộng cọc thì cộng thêm tiền hóa đơn. Nếu chưa cọc thì doanh thu chỉ là tiền hóa đơn.
                    revenue = rec.deposit_amount + invoice_revenue if rec.deposit_paid else invoice_revenue

            # Đảm bảo doanh thu không vượt quá tổng tiền của đơn đặt phòng
            if revenue > rec.amount_total:
                revenue = rec.amount_total
            rec.hotel_revenue = revenue

    @api.constrains('checkin_date', 'checkout_date')
    def _check_dates_valid(self):
        """Kiểm tra tính hợp lệ: Ngày trả phòng bắt buộc phải sau ngày nhận phòng"""
        for rec in self:
            if rec.checkin_date and rec.checkout_date:
                if rec.checkout_date <= rec.checkin_date:
                    raise ValueError("Checkout date must be after checkin date")

    @api.constrains('room_id', 'checkin_date', 'checkout_date', 'state')
    def _check_room_availability(self):
        """Ngăn chặn đặt trùng phòng trong cùng một khoảng thời gian"""
        for rec in self:
            if rec.is_folio and rec.room_id and rec.checkin_date and rec.checkout_date and rec.state != 'cancel':
                # Tìm các đơn đặt phòng của cùng phòng đó, không bị hủy và có thời gian giao nhau
                # Logic chồng chéo: Khoảng A kết thúc sau khi Khoảng B bắt đầu VÀ Khoảng A bắt đầu trước khi Khoảng B kết thúc
                domain = [
                    ('is_folio', '=', True),
                    ('room_id', '=', rec.room_id.id),
                    ('state', '!=', 'cancel'),
                    ('id', '!=', rec.id),
                    ('checkin_date', '<', rec.checkout_date),
                    ('checkout_date', '>', rec.checkin_date),
                ]
                overlapping = self.search(domain, limit=1)
                if overlapping:
                    # context_timestamp: Đổi giờ từ UTC (chuẩn CSDL) sang múi giờ hiện tại của user để báo lỗi đúng giờ địa phương
                    checkin_tz = fields.Datetime.context_timestamp(self, overlapping.checkin_date).strftime('%d/%m/%Y %H:%M')
                    checkout_tz = fields.Datetime.context_timestamp(self, overlapping.checkout_date).strftime('%d/%m/%Y %H:%M')
                    raise ValidationError(
                        f"Phòng {rec.room_id.name} đã được đặt lịch từ {checkin_tz} đến {checkout_tz}. Vui lòng chọn phòng hoặc thời gian khác."
                    )

    @api.onchange('room_id', 'checkin_date', 'checkout_date', 'payment_timing')
    def _onchange_hotel_booking(self):
        # BUG-004: Warn about invalid dates
        if self.checkin_date and self.checkout_date:
            if self.checkout_date <= self.checkin_date:
                return {'warning': {'title': 'Lỗi ngày', 'message': 'Ngày trả phòng phải sau ngày nhận phòng'}}

        # Tự động điền số tiền cọc bằng đúng giá 1 đêm của phòng nếu khách chọn Trả sau
        if self.payment_timing == 'postpaid' and self.room_id:
            self.deposit_amount = self.room_id.price_per_night
        else:
            self.deposit_amount = 0.0
            self.deposit_paid = False # Reset khi không phải trả sau

        if self.room_id and self.checkin_date and self.checkout_date:
            # Tính số đêm bằng cách chỉ lấy phần Ngày (date) trừ cho nhau, bỏ qua phần Giờ (time)
            checkin_date_part = self.checkin_date.date()
            checkout_date_part = self.checkout_date.date()
            diff = checkout_date_part - checkin_date_part
            days = diff.days if diff.days > 0 else 1 # Ensure at least 1 day for day-use

            # Ưu tiên lấy Sản phẩm Dịch vụ trực tiếp từ Phòng, nếu không có thì lấy từ Loại phòng
            product = self.room_id.product_id
            if not product and self.room_id.room_type_id:
                product = self.room_id.room_type_id.product_id

            if not product:
                # If still no product, we cannot proceed. Warn the user.
                return {'warning': {
                    'title': 'Lỗi cấu hình',
                    'message': f"Phòng '{self.room_id.name}' hoặc loại phòng của nó chưa được liên kết với một sản phẩm dịch vụ. Vui lòng kiểm tra lại cấu hình."
                }}
            else:
                line_values = {
                    'product_id': product.id,
                    'name': f"Tiền phòng {self.room_id.name} ({days} đêm)",
                    'product_uom_qty': days,
                    'price_unit': self.room_id.price_per_night,
                    'is_room_charge': True, # Đánh dấu dòng này là tiền phòng để không bị lẫn với dịch vụ
                }

                room_charge_lines = self.order_line.filtered(
                    lambda l: l.is_room_charge or (l.name or '').startswith('Tiền phòng ')
                )
                commands = [(2, line.id, 0) for line in room_charge_lines]
                commands.append((0, 0, line_values))
                self.order_line = commands

                # Nếu chuyển sang trả trước, bỏ các dòng trừ tiền cọc cũ (nếu có) vì khách sẽ thanh toán toàn bộ ngay
                if self.payment_timing == 'prepaid':
                    deduction_lines = self.order_line.filtered(lambda l: l.name and 'Trừ tiền cọc' in l.name)
                    if deduction_lines:
                        self.order_line = [(2, line.id, 0) for line in deduction_lines]

    @api.onchange('partner_id')
    def _onchange_hotel_partner(self):
        """Loyalty removed: no partner-specific warning."""
        return None

    checked_in = fields.Boolean(string='Đã nhận phòng', default=False, copy=False)

    calendar_name = fields.Char(string='Tên lịch', compute='_compute_calendar_name', store=False)

    def _compute_calendar_name(self):
        for rec in self:
            if rec.is_folio and rec.room_id and rec.partner_id:
                status = 'Đã check-in' if rec.checked_in else 'Đã đặt'
                rec.calendar_name = f"{rec.room_id.name} - {rec.partner_id.name} ({status})"
            else:
                rec.calendar_name = rec.name

    def _update_room_status(self):
        now = fields.Datetime.now()
        for rec in self.filtered(lambda r: r.is_folio and r.room_id and r.state == 'sale'):
            if rec.checkin_date and rec.checkout_date:
                # Realtime update: Chỉ đổi trạng thái phòng nếu ngày giờ hiện tại thực sự đang nằm trong lịch đặt phòng
                if rec.checkin_date <= now <= rec.checkout_date:
                    if rec.checked_in:
                        rec.room_id.status = 'occupied'
                    else:
                        rec.room_id.status = 'reserved'
                # Nếu là đơn tương lai (checkin_date > now), không can thiệp trạng thái phòng hiện tại.

    @api.model
    def create(self, vals):
        order = super(HotelFolio, self).create(vals)
        order._update_room_status()
        return order

    def write(self, vals):
        result = super(HotelFolio, self).write(vals)
        self._update_room_status()
        return result

    def action_confirm(self):
        res = super(HotelFolio, self).action_confirm()
        self._update_room_status()
        # booking history removed
        return res

    def action_cancel(self):
        """Khi một hóa đơn bị hủy, cập nhật trạng thái phòng thành trống."""
        # Xác định các phòng liên quan đến hóa đơn 'sale' đang bị hủy
        rooms_to_update = self.filtered(
            lambda r: r.is_folio and r.room_id and r.state == 'sale'
        ).mapped('room_id')

        res = super(HotelFolio, self).action_cancel()

        # Sau khi hủy, đặt lại trạng thái phòng thành 'available'
        # Đây là một bước đơn giản hóa; một hệ thống phức tạp hơn sẽ kiểm tra các đặt phòng khác.
        if rooms_to_update:
            rooms_to_update.write({'status': 'available'})

        # booking history and loyalty removed

        return res

    def action_checkin(self):
        now = fields.Datetime.now()
        for rec in self.filtered(lambda r: r.is_folio and r.room_id and r.state == 'sale'):
            # Kiểm tra đã đặt cọc nếu là trả sau
            if rec.payment_timing == 'postpaid' and not rec.deposit_paid:
                raise UserError('Không thể nhận phòng. Khách hàng chưa thanh toán tiền cọc.')

            # Kiểm tra thanh toán toàn bộ nếu chọn trả trước (prepaid)
            if rec.payment_timing == 'prepaid':
                posted_invoices = rec.invoice_ids.filtered(lambda m: m.state == 'posted')
                unpaid = posted_invoices.filtered(lambda m: m.payment_state not in ('paid', 'in_payment'))
                if not posted_invoices or unpaid:
                    raise UserError('Khách hàng chọn hình thức Thanh toán trước. Vui lòng tạo hóa đơn và thanh toán đầy đủ trước khi Check-in.')

            # Nếu phòng hiện đang trống, chỉ cho phép nhận phòng sớm trong khoảng thời gian hạn chế
            if rec.room_id.status == 'available' and rec.checkin_date and rec.checkin_date > now:
                early_threshold = timedelta(hours=3)
                if now + early_threshold < rec.checkin_date:
                    raise UserError(
                        f"Phòng đang trống, chỉ được check-in sớm trong vòng {int(early_threshold.total_seconds() // 3600)} giờ trước giờ nhận phòng."
                    )

            # If the guest arrives earlier than the booked checkin_date, update it
            if rec.checkin_date and rec.checkin_date > now:
                rec.checkin_date = now
            rec.checked_in = True
            rec.room_id.status = 'occupied'
        # Lệnh đặc biệt: Yêu cầu trình duyệt của người dùng (Client) tự động F5/reload lại trang để cập nhật màu sắc KanBan
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_checkout(self):
        now = fields.Datetime.now()
        for rec in self.filtered(lambda r: r.is_folio and r.room_id and r.state == 'sale' and r.checked_in):
            # Kiểm tra xem đơn đã được xuất hóa đơn chưa
            if rec.invoice_status == 'to invoice':
                raise UserError('Vui lòng tạo Hóa đơn cho tiền phòng và các dịch vụ phát sinh trước khi Check-out.')

            # Kiểm tra trạng thái thanh toán của các hóa đơn
            posted_invoices = rec.invoice_ids.filtered(lambda m: m.state == 'posted')
            if not posted_invoices:
                raise UserError('Chưa có hóa đơn nào được vào sổ. Vui lòng Tạo và Xác nhận hóa đơn trước khi Check-out.')
            if any(m.payment_state not in ('paid', 'in_payment') for m in posted_invoices):
                raise UserError('Khách hàng vẫn còn hóa đơn chưa thanh toán. Vui lòng Ghi nhận thanh toán trước khi Check-out.')

            # Cập nhật TẤT CẢ trong một lần write, bao gồm cả state
            rec.write({
                'checked_in': False,
                'checkout_date': now,
                'state': 'done',  
            })
            rec.room_id.status = 'dirty'
            
            rec._create_booking_history()  # Tạo lịch sử đặt phòng khi khách hoàn tất lưu trú
            # loyalty removed

        return True

    def action_done(self):
        res = super(HotelFolio, self).action_done()
        for rec in self.filtered(lambda r: r.is_folio and r.room_id):
            rec.room_id.status = 'dirty'
        return res


    # loyalty-related computations removed



    def action_create_combined_invoice(self):
        """Tạo hoá đơn từ sale.order (tiền phòng + dịch vụ trực tiếp trên order_line).

        Gọi phương thức tạo hoá đơn chuẩn của sale.order.
        """
        for rec in self:
            # Gọi phương thức tạo hoá đơn có sẵn trên sale.order nếu tồn tại
            created = False
            for meth in ('action_invoice_create', 'action_create_invoice', '_create_invoices', 'action_invoice'):
                fn = getattr(rec, meth, None)
                if fn:
                    try:
                        fn()
                        created = True
                        break
                    except Exception:
                        continue

            if not created:
                raise UserError('Hệ thống không tìm thấy phương thức tạo hoá đơn tự động — vui lòng tạo hóa đơn thủ công từ giao diện.')

        return True

    def action_apply_deposit_deduction(self):
        """Tạo 1 dòng order_line âm để trừ tiền cọc khỏi tổng hóa đơn"""
        for rec in self:
            if rec.payment_timing == 'prepaid':
                raise UserError('Hình thức Thanh toán trước không cần trừ tiền cọc.')
            if not rec.deposit_paid or rec.deposit_amount <= 0:
                raise UserError('Không có tiền cọc hợp lệ để trừ.')

            # Xóa các dòng trừ tiền cọc cũ nếu có
            for line in rec.order_line.filtered(lambda l: 'Trừ tiền cọc' in (l.name or '')):
                line.unlink()

            # Tìm sản phẩm phòng để tạo dòng trừ tiền cọc hợp lệ
            product = rec.room_id.product_id
            if not product and rec.room_id.room_type_id:
                product = rec.room_id.room_type_id.product_id
            if not product:
                raise UserError('Phải thiết lập sản phẩm cho phòng trước khi trừ tiền cọc.')

            rec.write({
                'order_line': [(0, 0, {
                    'product_id': product.id,
                    'product_uom': product.uom_id.id,
                    'name': f"Trừ tiền cọc ({rec.deposit_amount})",
                    'product_uom_qty': 1,
                    'price_unit': -rec.deposit_amount,
                    'is_room_charge': False,
                })]
            })
        return True
    
    # SERVICE
    @api.onchange('quick_service_id')
    def _onchange_quick_service(self):
        """Tự động điền giá khi chọn dịch vụ"""
        if self.quick_service_id:
            self.quick_service_price = self.quick_service_id.price
        else:
            self.quick_service_price = 0.0

    def add_quick_service(self):
        """Thêm nhanh dịch vụ vào folio"""
        self.ensure_one()
        
        if not self.quick_service_id:
            raise UserError('Vui lòng chọn dịch vụ cần thêm.')
        
        if self.quick_service_qty <= 0:
            raise UserError('Số lượng phải lớn hơn 0.')
        
        # LẤY GIÁ TRỰC TIẾP TỪ service
        price = self.quick_service_id.price
        
        # Tạo dịch vụ mới
        self.env['hotel.folio.service'].create({
            'folio_id': self.id,
            'service_id': self.quick_service_id.id,
            'quantity': self.quick_service_qty,
            'price_unit': price,
        })
        
        # Reset input fields
        self.write({
            'quick_service_id': False,
            'quick_service_qty': 1,
        })
        
        # Hiển thị thông báo và reload
        return {
            'type': 'ir.actions.client',
            'tag': 'reload',
            
        }
    def _create_booking_history(self):
        """Tạo lịch sử đặt phòng"""

        history_model = self.env['res.partner.booking.history']

        for rec in self:
            if not rec.partner_id:
                continue

            existing = history_model.search([
                ('folio_id', '=', rec.id)
            ], limit=1)

            if not existing:
                history_model.create({
                    'partner_id': rec.partner_id.id,
                    'folio_id': rec.id,
                    'notes': 'Tự động tạo khi khách hoàn tất lưu trú'
                })
from odoo import models, fields, api
from datetime import timedelta
from odoo.exceptions import UserError, ValidationError

class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    is_room_charge = fields.Boolean(string="Là tiền phòng", default=False, copy=False)


class HotelFolio(models.Model):
    _inherit = 'sale.order'

    is_folio = fields.Boolean(string='Là hồ sơ khách sạn', default=True)

    loyalty_tier_id = fields.Many2one(
        'hotel.loyalty.tier',
        related='partner_id.loyalty_tier_id',
        string='Hạng thành viên',
        readonly=True
    )
    room_id = fields.Many2one('hotel.room', string='Phòng')
    checkin_date = fields.Datetime(string='Ngày nhận phòng')
    checkout_date = fields.Datetime(string='Ngày trả phòng')
    payment_timing = fields.Selection([
        ('prepaid', 'Thanh toán trước'),
        ('postpaid', 'Thanh toán khi trả phòng')
    ], string='Hình thức thanh toán', default='postpaid', required=True)
    deposit_amount = fields.Float(string='Số tiền cọc')
    deposit_paid = fields.Boolean(string='Đã thanh toán cọc', default=False, copy=False)


    # Dịch vụ khách sạn
    folio_service_ids = fields.One2many(
        'hotel.folio.service',
        'folio_id',
        string='Các dịch vụ'
    )

    # Tổng giá trị dịch vụ
    service_amount = fields.Float(
        string='Tổng dịch vụ',
        compute='_compute_service_amount',
        store=True
    )

    # Loyalty points
    loyalty_points_earned = fields.Float(
        string='Điểm loyalty nhận được',
        compute='_compute_loyalty_points_earned',
        store=False
    )

    loyalty_discount_amount = fields.Float(
        string='Chiết khấu loyalty',
        compute='_compute_loyalty_discount',
        store=False
    )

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

                commands = []

                # Cú pháp (2, ID, 0) trong Odoo: Xóa bản ghi (record) có ID tương ứng ra khỏi cơ sở dữ liệu
                for line in self.order_line.filtered(lambda l: l.is_room_charge):
                    commands.append((2, line.id, 0)) # Lệnh xóa

                # Cú pháp (0, 0, {values}) trong Odoo: Tạo mới một bản ghi liên kết với các giá trị truyền vào
                commands.append((0, 0, line_values)) # Lệnh tạo mới
                self.order_line = commands

    @api.onchange('partner_id')
    def _onchange_hotel_partner(self):
        """Hiển thị cảnh báo ưu đãi nếu khách hàng có hạng thành viên"""
        if self.is_folio and self.partner_id and self.partner_id.loyalty_tier_id:
            tier = self.partner_id.loyalty_tier_id
            message = f"Khách hàng {self.partner_id.name} là thành viên hạng {tier.name}."
            if tier.discount_percentage > 0:
                message += f"\n- Được hưởng chiết khấu: {tier.discount_percentage}%."
            if tier.description:
                message += f"\n- Ưu đãi khác: {tier.description}"
            # Trả về một dictionary 'warning' để Odoo tự động bật popup trên giao diện
            return {'warning': {'title': '🌟 Khách hàng VIP', 'message': message}}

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

        # Tạo lịch sử đặt phòng ngay khi xác nhận hóa đơn
        for rec in self.filtered(lambda r: r.is_folio and r.partner_id):
            existing = self.env['res.partner.booking.history'].search([('folio_id', '=', rec.id)])
            if not existing:
                self.env['res.partner.booking.history'].create({
                    'partner_id': rec.partner_id.id,
                    'folio_id': rec.id,
                })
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

        # Xóa lịch sử đặt phòng nếu đơn bị hủy để đồng bộ với tổng chi tiêu
        histories = self.env['res.partner.booking.history'].search([('folio_id', 'in', self.ids)])
        if histories:
            histories.unlink()

        # Xóa/Thu hồi điểm loyalty nếu đơn bị hủy sau khi đã được cộng điểm
        loyalty_points = self.env['hotel.loyalty.point'].search([('folio_id', 'in', self.ids)])
        if loyalty_points:
            loyalty_points.unlink()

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

            # If the guest arrives earlier than the booked checkin_date, update it
            if rec.checkin_date and rec.checkin_date > now:
                rec.checkin_date = now
            rec.checked_in = True
            rec.room_id.status = 'occupied'
        # Lệnh đặc biệt: Yêu cầu trình duyệt của người dùng (Client) tự động F5/reload lại trang để cập nhật màu sắc KanBan
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_checkout(self):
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

            rec.checked_in = False
            rec.room_id.status = 'dirty'

            # Cộng điểm loyalty ngay khi check-out thành công
            rec._add_loyalty_points()

        return True

    def action_done(self):
        res = super(HotelFolio, self).action_done()
        for rec in self.filtered(lambda r: r.is_folio and r.room_id):
            rec.room_id.status = 'dirty'
        return res

    @api.depends('folio_service_ids.price_total')
    def _compute_service_amount(self):
        for rec in self:
            rec.service_amount = sum(s.price_total for s in rec.folio_service_ids)

    @api.depends('checkin_date', 'checkout_date', 'partner_id', 'folio_service_ids')
    def _compute_loyalty_points_earned(self):
        """Tính toán điểm loyalty sẽ nhận được"""
        for rec in self:
            if not rec.partner_id or not rec.partner_id.loyalty_id:
                rec.loyalty_points_earned = 0
                continue

            points = 0
            loyalty = rec.partner_id.loyalty_id

            # Điểm từ số đêm
            if rec.checkin_date and rec.checkout_date:
                # Correctly calculate the number of nights by comparing dates only
                checkin_date_part = rec.checkin_date.date()
                checkout_date_part = rec.checkout_date.date()
                diff = checkout_date_part - checkin_date_part
                nights = diff.days if diff.days > 0 else 1 # Ensure at least 1 day for day-use
                points += nights * loyalty.points_per_night

            # Điểm từ dịch vụ
            service_spending = rec.service_amount
            if service_spending > 0:
                points += (service_spending / 1000) * loyalty.points_per_spending

            rec.loyalty_points_earned = points

    @api.depends('partner_id', 'amount_total')
    def _compute_loyalty_discount(self):
        """Tính toán chiết khấu dựa trên hạng loyalty"""
        for rec in self:
            if not rec.partner_id or not rec.partner_id.loyalty_tier_id:
                rec.loyalty_discount_amount = 0
                continue

            tier = rec.partner_id.loyalty_tier_id
            discount_pct = tier.discount_percentage
            rec.loyalty_discount_amount = rec.amount_total * discount_pct / 100

    def _add_loyalty_points(self):
        """Thêm điểm loyalty cho khách hàng"""
        HotelLoyaltyPoint = self.env['hotel.loyalty.point']

        for rec in self:
            if not rec.partner_id or not rec.partner_id.loyalty_id:
                continue

            # Tránh cộng đúp điểm nếu hóa đơn này đã được cộng rồi
            existing_points = HotelLoyaltyPoint.search([('folio_id', '=', rec.id), ('transaction_type', '=', 'earn')])
            if existing_points:
                continue

            points = rec.loyalty_points_earned
            if points > 0:
                # Tính ngày hết hạn (365 ngày từ hôm nay)
                expiry_date = fields.Date.today() + timedelta(days=365)

                HotelLoyaltyPoint.create({
                    'partner_id': rec.partner_id.id,
                    'folio_id': rec.id,
                    'transaction_type': 'earn',
                    'points': points,
                    'description': f'Tích lũy từ hóa đơn {rec.name}',
                    'expiry_date': expiry_date
                })

    def action_add_service(self):
        """Action để thêm dịch vụ vào hóa đơn"""
        return {
            'type': 'ir.actions.act_window',
            'name': 'Thêm dịch vụ',
            'res_model': 'hotel.folio.service',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_folio_id': self.id}
        }

    def action_apply_loyalty_discount(self):
        """Tạo 1 dòng order_line mang giá trị ÂM để trừ tiền chiết khấu loyalty vào tổng hóa đơn"""
        for rec in self:
            if rec.loyalty_discount_amount <= 0:
                raise UserError('Khách hàng chưa đủ điều kiện nhận chiết khấu.')

            # Xóa các dòng giảm giá loyalty cũ nếu có (để tính lại nếu update)
            for line in rec.order_line.filtered(lambda l: 'Chiết khấu hạng' in l.name):
                line.unlink()

            # Thêm dòng mới mang giá trị âm để trừ tiền
            rec.write({
                'order_line': [(0, 0, {
                    'name': f"Chiết khấu hạng thành viên ({rec.partner_id.loyalty_tier_id.name})",
                    'product_uom_qty': 1,
                    'price_unit': -rec.loyalty_discount_amount, # Số âm
                    'is_room_charge': False,
                })]
            })
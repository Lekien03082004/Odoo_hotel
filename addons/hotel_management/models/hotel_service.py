from odoo import models, fields, api

class HotelService(models.Model):
    _name = 'hotel.service'
    _description = 'Hotel Service'

    name = fields.Char(string='Tên dịch vụ', required=True)
    code = fields.Char(string='Mã dịch vụ', required=True)
    description = fields.Text(string='Mô tả')

    # Dịch vụ có thể được tính toán theo đêm hay không
    is_per_night = fields.Boolean(string='Tính theo đêm', default=False)

    # Liên kết với product
    product_id = fields.Many2one(
        'product.product',
        string='Sản phẩm liên kết',
        required=False,
        domain=[('type', '=', 'service')]
    )

    # Giá dịch vụ
    # price = fields.Float(string='Giá dịch vụ', compute='_compute_price', store=True)
    price = fields.Float(string='Giá dịch vụ', required=True, default=0.0)
    # @api.depends('product_id.list_price')
    # def _compute_price(self):
    #     for rec in self:
    #         rec.price = rec.product_id.list_price if rec.product_id else 0.0

    # Phân loại dịch vụ
    service_category = fields.Selection([
        ('food_beverage', 'Thực phẩm & Đồ uống'),
        ('wellness', 'Spa & Wellness'),
        ('recreation', 'Giải trí & Thể thao'),
        ('facility', 'Tiện ích'),
        ('transport', 'Vận chuyển'),
        ('cleaning', 'Giặt ủi & Dọn dẹp'),
        ('other', 'Khác')
    ], string='Loại dịch vụ', required=True)

    active = fields.Boolean(string='Hoạt động', default=True)

    # Số lần sử dụng
    usage_count = fields.Integer(string='Số lần sử dụng', compute='_compute_usage_count')

    def _compute_usage_count(self):
        for rec in self:
            if rec.id:
                # Đếm số lần dịch vụ này được sử dụng trên sale.order.line
                rec.usage_count = self.env['sale.order.line'].search_count([
                    ('service_id', '=', rec.id)
                ])
            else:
                rec.usage_count = 0

    _sql_constraints = [
        ('code_unique', 'unique(code)', 'Mã dịch vụ phải là duy nhất.'),
    ]
    
    
class HotelFolioService(models.Model):
    _name = 'hotel.folio.service'
    _description = 'Hotel Folio Service Line'

    folio_id = fields.Many2one(
        'sale.order',
        string='Hóa đơn đặt phòng',
        required=True,
        ondelete='cascade'
    )

    service_id = fields.Many2one(
        'hotel.service',
        string='Dịch vụ',
        required=True
    )

    quantity = fields.Integer(string='Số lượng', default=1)

    # Giá từ service hoặc có thể custom
    price_unit = fields.Float(
        string='Giá dơn vị',
        default=0.0
    )

    # Tính theo đêm hay không
    is_per_night = fields.Boolean(
        string='Tính theo đêm',
        related='service_id.is_per_night',
        readonly=True
    )

    # Tổng giá
    price_total = fields.Float(
        string='Tổng cộng',
        compute='_compute_price_total',
        store=True
    )

    # Ngày thêm dịch vụ
    date_added = fields.Datetime(string='Ngày thêm', default=fields.Datetime.now)

    # Người thêm dịch vụ
    added_by = fields.Many2one(
        'res.users',
        string='Người thêm',
        default=lambda self: self.env.user,
        readonly=True
    )

    notes = fields.Text(string='Ghi chú')

    @api.onchange('service_id')
    def _onchange_service_id(self):
        """Tự động điền giá tiền khi nhân viên chọn dịch vụ"""
        if self.service_id:
            self.price_unit = self.service_id.price

    @api.depends('quantity', 'price_unit', 'is_per_night', 'folio_id.checkout_date', 'folio_id.checkin_date')
    def _compute_price_total(self):
        """Tính tổng tiền = Số lượng * Đơn giá. Nếu dịch vụ tính theo đêm (is_per_night) thì nhân thêm cho số đêm"""
        for rec in self:
            if rec.is_per_night:
                if rec.folio_id and rec.folio_id.checkin_date and rec.folio_id.checkout_date:
                    checkin_date_part = rec.folio_id.checkin_date.date()
                    checkout_date_part = rec.folio_id.checkout_date.date()
                    diff = checkout_date_part - checkin_date_part
                    nights = diff.days if diff.days > 0 else 1 # Ensure at least 1 day for day-use
                    rec.price_total = rec.quantity * rec.price_unit * nights
                else:
                    rec.price_total = 0.0
            else:
                rec.price_total = rec.quantity * rec.price_unit
                
    # Update
    @api.model_create_multi
    def create(self, vals_list):
        """Khi tạo dịch vụ mới, tự động thêm vào order_line của sale.order"""
        records = super().create(vals_list)
        for record in records:
            record._sync_to_sale_order_line()
        return records

    def write(self, vals):
        """Khi cập nhật dịch vụ, đồng bộ lại order_line"""
        res = super().write(vals)
        for record in self:
            record._sync_to_sale_order_line()
        return res

    def unlink(self):
        """Khi xóa dịch vụ, xóa cả order_line tương ứng"""
        for record in self:
            # Tìm và xóa order_line liên quan
            sale_order = record.folio_id
            if sale_order and record.service_id.product_id:
                lines_to_remove = sale_order.order_line.filtered(
                    lambda l: l.product_id == record.service_id.product_id 
                    and not l.is_room_charge
                    and 'Dịch vụ' in l.name
                )
                lines_to_remove.unlink()
        return super().unlink()

    def _sync_to_sale_order_line(self):
        """Đồng bộ dịch vụ này thành một dòng trong sale.order.line và invoice"""
        self.ensure_one()
        if not self.service_id.product_id:
            return

        sale_order = self.folio_id
        if not sale_order:
            return

        # Tìm dòng order_line hiện có
        existing_lines = sale_order.order_line.filtered(
            lambda l: l.product_id == self.service_id.product_id 
            and not l.is_room_charge
        )
        
        order_line = None
        if existing_lines:
            existing_lines.write({
                'product_uom_qty': self.quantity,
                'price_unit': self.price_unit,
            })
            order_line = existing_lines[0]
        else:
            # Tạo order_line mới
            order_line = self.env['sale.order.line'].create({
                'order_id': sale_order.id,
                'product_id': self.service_id.product_id.id,
                'name': self.service_id.name,
                'product_uom_qty': self.quantity,
                'price_unit': self.price_unit,
                'is_room_charge': False,
            })
        
        # ⭐ QUAN TRỌNG: Cập nhật hóa đơn nếu đã tồn tại
        if sale_order.invoice_ids:
            for invoice in sale_order.invoice_ids.filtered(lambda inv: inv.state == 'draft'):
                # Tìm invoice line cũ
                existing_inv_line = invoice.invoice_line_ids.filtered(
                    lambda l: l.product_id == self.service_id.product_id
                )
                
                if existing_inv_line:
                    # Cập nhật invoice line hiện có
                    existing_inv_line.write({
                        'quantity': self.quantity,
                        'price_unit': self.price_unit,
                    })
                else:
                    # Tạo invoice line mới từ order_line
                    inv_line_vals = {
                        'move_id': invoice.id,
                        'product_id': order_line.product_id.id,
                        'name': order_line.name,
                        'quantity': order_line.product_uom_qty,
                        'price_unit': order_line.price_unit,
                        'tax_ids': [(6, 0, order_line.tax_id.ids)],
                    }
                    self.env['account.move.line'].create(inv_line_vals)
                
                # Cập nhật lại tổng tiền hóa đơn
                invoice._recompute_dynamic_lines()




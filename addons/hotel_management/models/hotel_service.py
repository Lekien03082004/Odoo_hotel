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
    price = fields.Float(string='Giá dịch vụ', compute='_compute_price', store=True)

    @api.depends('product_id.list_price')
    def _compute_price(self):
        for rec in self:
            rec.price = rec.product_id.list_price if rec.product_id else 0.0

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




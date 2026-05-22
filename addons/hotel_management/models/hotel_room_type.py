from odoo import models, fields, api

class HotelRoomType(models.Model):
    _name = 'hotel.room.type'
    _description = 'Hotel Room Type'

    name = fields.Char(string='Tên loại phòng', required=True)
    code = fields.Char(string='Mã loại phòng', required=True)
    price_per_night = fields.Float(string='Giá mỗi đêm', required=True)
    description = fields.Text(string='Mô tả')

    active = fields.Boolean(string='Hoạt động', default=True)

    product_id = fields.Many2one(
        'product.product',
        string='Sản phẩm dịch vụ loại phòng',
        ondelete='set null',
        help='Sản phẩm dịch vụ đại diện cho loại phòng này trong hóa đơn.'
    )

    _sql_constraints = [
        ('code_unique', 'unique(code)', 'Mã loại phòng phải là duy nhất.'),
    ]

    @api.model
    def create(self, vals):
        # Tạo loại phòng trước
        room_type = super(HotelRoomType, self).create(vals)

        # Tạo sản phẩm dịch vụ tương ứng
        product_vals = {
            'name': f"Tiền phòng - {room_type.name}",
            'type': 'service',
            'list_price': room_type.price_per_night,
            'sale_ok': True,
            'purchase_ok': False,
        }
        product = self.env['product.product'].create(product_vals)

        # Cập nhật product_id cho loại phòng
        room_type.write({'product_id': product.id})

        return room_type

    def write(self, vals):
        res = super(HotelRoomType, self).write(vals)
        if 'name' in vals or 'price_per_night' in vals:
            for rec in self:
                if rec.product_id:
                    product_update_vals = {}
                    if 'name' in vals:
                        product_update_vals['name'] = f"Tiền phòng - {rec.name}"
                    if 'price_per_night' in vals:
                        product_update_vals['list_price'] = rec.price_per_night
                    if product_update_vals:
                        rec.product_id.write(product_update_vals)
        return res

    def unlink(self):
        for rec in self:
            if rec.product_id:
                rec.product_id.unlink()
        return super(HotelRoomType, self).unlink()
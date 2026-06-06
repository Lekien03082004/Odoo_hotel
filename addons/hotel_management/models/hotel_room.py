from odoo import models, fields, api

class HotelRoom(models.Model):
    _name = 'hotel.room'
    _description = 'Hotel Room'
    _sql_constraints = [
            (
                'unique_room_per_floor',
                'unique(name, floor)',
                'Số phòng đã tồn tại trên tầng này!'
            )
        ]
    
    
    name = fields.Char(string='Số phòng', required=True)
    floor = fields.Integer(string='Tầng')
    price_per_night = fields.Float(string='Giá mỗi đêm', default=0.0)
    room_type_id = fields.Many2one('hotel.room.type', string='Loại phòng')

    # Dùng Selection thay vì Many2one tới model chưa tồn tại để test registry trước
    status = fields.Selection([
        ('available', 'Trống'),
        ('reserved', 'Đã đặt trước'),
        ('occupied', 'Đang ở'),
        ('dirty', 'Cần dọn dẹp'),
        ('maintenance', 'Bảo trì')
    ], default='available', string='Trạng thái')

    product_id = fields.Many2one('product.product', string='Dịch vụ phòng')

    # BỎ trường current_folio_id nếu nó đang gây lỗi depend vào id
    # Chúng ta sẽ dùng một trường compute KHÔNG lưu trữ và KHÔNG dùng depends
    current_folio_id = fields.Many2one('sale.order', compute='_compute_current_folio', string='Hóa đơn hiện tại')

    color = fields.Integer(string='Màu sắc', compute='_compute_color', store=True)

    @api.onchange('room_type_id')
    def _onchange_room_type_id(self):
        """Tự động cập nhật giá phòng dựa trên loại phòng."""
        if self.room_type_id: # Kiểm tra room_type_id có tồn tại
            self.price_per_night = self.room_type_id.price_per_night # Cập nhật giá
            self.product_id = self.room_type_id.product_id # Cập nhật sản phẩm liên kết

    @api.depends('status')
    def _compute_color(self):
        for rec in self:
            mapping = {'available': 10, 'reserved': 4, 'occupied': 1, 'dirty': 3, 'maintenance': 0}
            rec.color = mapping.get(rec.status, 0)

    def _compute_current_folio(self):
        """
        Hàm tìm ra Hóa đơn đặt phòng đang diễn ra TẠI THỜI ĐIỂM NÀY của phòng.
        ĐẶC BIỆT: Cố tình KHÔNG dùng @api.depends('id') để tránh lỗi ValueError (Cache Miss) của Odoo khi đang tạo mới phòng.
        """
        now = fields.Datetime.now()
        for rec in self:
            # Kiểm tra an toàn: Lấy ID đã lưu thật trong DB (_origin.id) thay vì ID ảo trong bộ nhớ tạm khi đang edit form
            res_id = rec._origin.id if rec._origin else rec.id
            if res_id:
                folio = self.env['sale.order'].search([
                    ('room_id', '=', res_id),
                    ('is_folio', '=', True),
                    ('state', '=', 'sale'),
                    ('checkin_date', '<=', now),
                    ('checkout_date', '>=', now)
                ], limit=1)
                rec.current_folio_id = folio
            else:
                rec.current_folio_id = False

    def action_checkin_from_room(self):
        self.ensure_one()
        if self.current_folio_id:
            return self.current_folio_id.action_checkin()
        return True

    def action_checkout_from_room(self):
        self.ensure_one()
        if self.current_folio_id:
            self.current_folio_id.action_checkout()
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_room_ready(self):
        """Sets the room status to 'available'."""
        self.write({'status': 'available'})
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_room_maintenance(self):
        """Sets the room status to 'maintenance'."""
        self.write({'status': 'maintenance'})
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    @api.model
    def _cron_update_room_status(self):
        """Hàm Cron chạy nền (background) tự động định kỳ mỗi 15 phút.
        Tự động kiểm tra đồng hồ hệ thống để chuyển phòng sang trạng thái Đã đặt/Trống."""
        now = fields.Datetime.now()
        # Tối ưu hóa: Chỉ quét các phòng đang trống, đã đặt, hoặc đang ở. Bỏ qua phòng Cần dọn dẹp hoặc Bảo trì vì cần Lễ tân xác nhận tay.
        rooms = self.search([('status', 'in', ['available', 'reserved', 'occupied'])])
        for room in rooms:
            # Tìm booking hiện tại đang diễn ra
            current_folio = self.env['sale.order'].search([
                ('room_id', '=', room.id),
                ('is_folio', '=', True),
                ('state', '=', 'sale'),
                ('checkin_date', '<=', now),
                ('checkout_date', '>=', now)
            ], limit=1)

            if current_folio:
                expected_status = 'occupied' if current_folio.checked_in else 'reserved'
                if room.status != expected_status:
                    room.status = expected_status
            else:
                # Nếu không có booking nào lúc này, tự động trả về Trống (Available)
                if room.status in ['reserved', 'occupied']:
                    room.status = 'available'

    @api.model
    def create(self, vals):
        # Đảm bảo tạo product không gây loop
        res = super(HotelRoom, self).create(vals)
        return res
    
    def name_get(self):
        result = []
        for room in self:
            name = f"{room.name} - Tầng {room.floor}" if room.floor else room.name
            if room.room_type_id:
                name += f" ({room.room_type_id.name})"
            result.append((room.id, name))
        return result
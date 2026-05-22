from odoo import models, fields, api
from datetime import datetime, timedelta

class HotelLoyalty(models.Model):
    _name = 'hotel.loyalty'
    _description = 'Hotel Loyalty Program'

    name = fields.Char(string='Tên chương trình', required=True)
    code = fields.Char(string='Mã chương trình', required=True)

    # Mô tả chương trình
    description = fields.Text(string='Mô tả')

    # Điểm tích lũy mỗi đêm (1 đêm = ? điểm)
    points_per_night = fields.Float(string='Điểm mỗi đêm', default=10.0)

    # Điểm tích lũy cho mỗi 1000 VND chi tiêu cho dịch vụ
    points_per_spending = fields.Float(string='Điểm mỗi 1000 VND dịch vụ', default=1.0)

    # Hạng thành viên của chương trình
    tier_ids = fields.One2many('hotel.loyalty.tier', 'loyalty_id', string='Các hạng thành viên')

    active = fields.Boolean(string='Hoạt động', default=True)

    # Ngày tạo
    created_date = fields.Date(string='Ngày tạo', default=fields.Date.today)

    _sql_constraints = [
        ('code_unique', 'unique(code)', 'Mã chương trình phải là duy nhất.'),
    ]


class HotelLoyaltyTier(models.Model):
    _name = 'hotel.loyalty.tier'
    _description = 'Hotel Loyalty Tier'

    loyalty_id = fields.Many2one('hotel.loyalty', string='Chương trình loyalty', required=True, ondelete='cascade')

    name = fields.Char(string='Tên hạng', required=True)  # VD: Silver, Gold, Platinum
    code = fields.Char(string='Mã hạng', required=True)

    # Điều kiện để lên hạng này (minimum points)
    min_points = fields.Float(string='Điểm tối thiểu', required=True)

    # Số kỳ lưu tối thiểu để lên hạng này
    min_stays = fields.Integer(string='Số lần lưu tối thiểu', default=0)

    # Ưu đãi của hạng này
    discount_percentage = fields.Float(string='Chiết khấu (%)', default=0.0)
    description = fields.Text(string='Lợi ích')

    color = fields.Char(string='Màu', help='HEX color code')
    sequence = fields.Integer(string='Thứ tự', default=10)

    _order = 'sequence'


class HotelLoyaltyPoint(models.Model):
    _name = 'hotel.loyalty.point'
    _description = 'Hotel Loyalty Point Transaction'

    partner_id = fields.Many2one(
        'res.partner',
        string='Khách hàng',
        required=True,
        ondelete='cascade',
        domain=[('is_company', '=', False)]
    )

    folio_id = fields.Many2one(
        'sale.order',
        string='Hóa đơn đặt phòng',
        readonly=True
    )

    # Loại giao dịch
    transaction_type = fields.Selection([
        ('earn', 'Tích lũy'),
        ('redeem', 'Sử dụng'),
        ('adjust', 'Điều chỉnh'),
        ('expire', 'Hết hạn'),
    ], string='Loại giao dịch', required=True, default='earn')

    # Số điểm
    points = fields.Float(string='Số điểm', required=True)

    # Mô tả
    description = fields.Text(string='Mô tả')

    # Ngày giao dịch
    transaction_date = fields.Datetime(string='Ngày giao dịch', default=fields.Datetime.now)

    # Ngày hết hạn (nếu là tích lũy)
    expiry_date = fields.Date(string='Ngày hết hạn')

    # Người tạo (admin)
    created_by = fields.Many2one(
        'res.users',
        string='Người tạo',
        default=lambda self: self.env.user,
        readonly=True
    )

    active = fields.Boolean(string='Hoạt động', default=True, readonly=True)

    @api.model
    def create(self, vals):
        # Ghi đè hàm tạo (create): Mỗi khi có 1 lịch sử cộng/trừ điểm mới được sinh ra -> Kích hoạt tính lại Hạng thành viên của khách đó
        point = super(HotelLoyaltyPoint, self).create(vals)
        if point.partner_id:
            point.partner_id._update_loyalty_tier()
        return point

    def write(self, vals):
        partners_before = self.mapped('partner_id')
        res = super(HotelLoyaltyPoint, self).write(vals)
        partners_after = self.mapped('partner_id')
        all_affected_partners = partners_before | partners_after
        if all_affected_partners:
            all_affected_partners._update_loyalty_tier()
        return res

    def unlink(self):
        partners_to_update = self.mapped('partner_id')
        res = super(HotelLoyaltyPoint, self).unlink()
        if partners_to_update:
            partners_to_update._update_loyalty_tier()
        return res


class ResPartnerLoyalty(models.Model):
    _inherit = 'res.partner'

    # Vai trò liên hệ
    hotel_role = fields.Selection([
        ('guest', 'Khách hàng lưu trú'),
        ('employee', 'Nhân viên khách sạn'),
        ('owner', 'Chủ / Quản lý'),
        ('vendor', 'Nhà cung cấp / Đối tác'),
    ], string='Vai trò', default='guest')

    # Loại khách
    partner_type = fields.Selection([
        ('regular', 'Khách thường'),
        ('vip', 'Khách VIP'),
        ('corporate', 'Khách doanh nghiệp'),
    ], string='Loại khách', default='regular')

    # Chương trình loyalty
    loyalty_id = fields.Many2one(
        'hotel.loyalty',
        string='Chương trình loyalty',
        help='Chương trình loyalty mà khách đang tham gia'
    )

    # Tổng điểm loyalty hiện tại
    loyalty_points = fields.Float(
        string='Tổng điểm loyalty',
        compute='_compute_loyalty_points'
    )

    # Hạng membership hiện tại
    loyalty_tier_id = fields.Many2one(
        'hotel.loyalty.tier',
        string='Hạng thành viên',
        compute='_compute_loyalty_tier'
    )

    # Số lần lưu tại khách sạn
    total_stays = fields.Integer(
        string='Tổng số lần lưu',
        compute='_compute_total_stays'
    )

    # Tổng doanh thu từ khách
    total_spent = fields.Float(
        string='Tổng chi tiêu',
        compute='_compute_total_spent'
    )

    # Ghi chú khỏa sạn (sở thích, dị ứng, etc)
    hotel_notes = fields.Text(string='Ghi chú khỏa sạn')

    # Lịch sử đặt phòng
    booking_history_ids = fields.One2many(
        'res.partner.booking.history',
        'partner_id',
        string='Lịch sử đặt phòng'
    )

    def _compute_loyalty_points(self):
        if not self.ids:
            self.loyalty_points = 0.0
            return
        # ĐẶC BIỆT: Sử dụng read_group thay vì vòng lặp search().
        # read_group gọi thẳng lệnh "GROUP BY partner_id, SUM(points)" xuống PostgreSQL,
        # giúp tính tổng điểm cho hàng ngàn khách hàng chỉ trong 1 câu truy vấn siêu nhanh.
        grouped_data = self.env['hotel.loyalty.point'].read_group(
            [('partner_id', 'in', self.ids), ('active', '=', True)],
            ['partner_id', 'points:sum'],
            ['partner_id']
        )
        points_map = {data['partner_id'][0]: data['points'] for data in grouped_data}
        for rec in self:
            rec.loyalty_points = points_map.get(rec.id, 0.0)

    @api.depends('loyalty_points', 'loyalty_id', 'total_stays')
    def _compute_loyalty_tier(self):
        for rec in self:
            if not rec.loyalty_id:
                rec.loyalty_tier_id = False
                continue

            # Lọc toàn bộ các hạng (tier) trong hệ thống, xem hạng nào khách thỏa mãn CẢ 2 ĐIỀU KIỆN (Điểm và Số lần ở)
            # Sau đó sắp xếp (sorted) theo điểm từ cao xuống thấp, và lấy hạng cao nhất (phần tử [0])
            valid_tiers = rec.loyalty_id.tier_ids.filtered(
                lambda t: t.min_points <= rec.loyalty_points and t.min_stays <= rec.total_stays
            ).sorted(key=lambda t: t.min_points, reverse=True)

            rec.loyalty_tier_id = valid_tiers[0] if valid_tiers else False

    def _compute_total_stays(self):
        if not self.ids:
            self.total_stays = 0
            return
        grouped_data = self.env['sale.order'].read_group(
            [
                ('partner_id', 'in', self.ids),
                ('is_folio', '=', True),
                ('state', 'in', ['sale', 'done'])
            ],
            ['partner_id'],
            ['partner_id']
        )
        stays_map = {data['partner_id'][0]: data['partner_id_count'] for data in grouped_data}
        for rec in self:
            rec.total_stays = stays_map.get(rec.id, 0)

    def _compute_total_spent(self):
        if not self.ids:
            self.total_spent = 0.0
            return
        grouped_data = self.env['sale.order'].read_group(
            [
                ('partner_id', 'in', self.ids),
                ('is_folio', '=', True),
                ('state', 'in', ['sale', 'done'])
            ],
            ['partner_id', 'hotel_revenue:sum'],
            ['partner_id']
        )
        spent_map = {data['partner_id'][0]: data['hotel_revenue'] for data in grouped_data}
        for rec in self:
            rec.total_spent = spent_map.get(rec.id, 0.0)

    def _update_loyalty_tier(self):
        """Cập nhật hạng thành viên"""
        self._compute_loyalty_tier()

class ResPartnerBookingHistory(models.Model):
    _name = 'res.partner.booking.history'
    _description = 'Partner Booking History'

    partner_id = fields.Many2one('res.partner', string='Khách hàng', required=True, ondelete='cascade')

    folio_id = fields.Many2one(
        'sale.order',
        string='Hóa đơn',
        required=True,
        readonly=True
    )

    room_id = fields.Many2one(
        'hotel.room',
        string='Phòng',
        related='folio_id.room_id',
        readonly=True
    )

    checkin_date = fields.Datetime(
        string='Ngày nhận phòng',
        related='folio_id.checkin_date',
        readonly=True
    )

    checkout_date = fields.Datetime(
        string='Ngày trả phòng',
        related='folio_id.checkout_date',
        readonly=True
    )

    amount_total = fields.Monetary(
        string='Tổng tiền',
        related='folio_id.amount_total',
        currency_field='currency_id',
        readonly=True
    )

    currency_id = fields.Many2one(
        'res.currency',
        related='folio_id.currency_id',
        readonly=True,
        store=False,
    )

    loyalty_points_earned = fields.Float(
        string='Điểm loyalty nhận được',
        related='folio_id.loyalty_points_earned',
        readonly=True
    )

    notes = fields.Text(string='Ghi chú')


    # Ensure loyalty.code is unique at DB level
    # (moved from field parameter to SQL constraint)

from odoo import models, fields, api

class ResPartner(models.Model):
    _inherit = 'res.partner'

    hotel_role = fields.Selection([
        ('guest', 'Khách hàng lưu trú'),
        ('employee', 'Nhân viên khách sạn'),
        ('owner', 'Chủ / Quản lý'),
        ('vendor', 'Nhà cung cấp / Đối tác'),
    ], string='Vai trò', default='guest')

    partner_type = fields.Selection([
        ('regular', 'Khách thường'),
        ('vip', 'Khách VIP'),
        ('corporate', 'Khách doanh nghiệp'),
    ], string='Loại khách', default='regular')

    hotel_notes = fields.Text(string='Ghi chú khách sạn')
    
    booking_history_ids = fields.One2many(
        'res.partner.booking.history',
        'partner_id',
        string='Lịch sử đặt phòng'
    )


class ResPartnerBookingHistory(models.Model):
    _name = 'res.partner.booking.history'
    _description = 'Partner Booking History'

    partner_id = fields.Many2one('res.partner', string='Khách hàng', required=True, ondelete='cascade')
    folio_id = fields.Many2one('sale.order', string='Hóa đơn', required=True, readonly=True)
    room_id = fields.Many2one('hotel.room', string='Phòng', related='folio_id.room_id', readonly=True)
    checkin_date = fields.Datetime(string='Ngày nhận phòng', related='folio_id.checkin_date', readonly=True)
    checkout_date = fields.Datetime(string='Ngày trả phòng', related='folio_id.checkout_date', readonly=True)
    amount_total = fields.Monetary(string='Tổng tiền', related='folio_id.amount_total', currency_field='currency_id', readonly=True)
    currency_id = fields.Many2one('res.currency', related='folio_id.currency_id', readonly=True, store=False)
    notes = fields.Text(string='Ghi chú')
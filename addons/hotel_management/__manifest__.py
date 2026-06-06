{
    'name': 'Hotel Management System',
    'version': '1.0',
    'category': 'Sales',
    'summary': 'Quản lý khách sạn, đặt phòng và dịch vụ',
    'depends': ['sale_management', 'stock', 'product', 'sale'],
    'data': [
        'security/hotel_security.xml',
        'security/ir.model.access.csv',
        'data/ir_cron.xml',
        'data/hotel_service_data.xml',
        'views/hotel_room_views.xml',
        'views/hotel_room_type_views.xml',
        'views/hotel_service_views.xml',
        'views/hotel_folio_views.xml',
        'views/res_partner_views.xml',
        
    ],
    'license': 'LGPL-3',
    'installable': True,
    'application': True,
}
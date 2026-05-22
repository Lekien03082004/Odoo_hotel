import os
import odoo
from odoo import api, SUPERUSER_ID


def migrate_rooms(env=None):
    if env is None:
        # Initialize env from config
        db_name = os.environ.get('DB_NAME', 'postgres')
        odoo.tools.config.parse_config([
            '-c', '/etc/odoo/odoo.conf',
            '-d', db_name,
            '--db_host', os.environ.get('DB_HOST', 'db'),
            '--db_user', os.environ.get('DB_USER', 'odoo'),
            '--db_password', os.environ.get('DB_PASSWORD', 'odoo'),
        ])
        registry = odoo.registry(odoo.tools.config['db_name'])
        with registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            _run_migration(env)
            return
    else:
        _run_migration(env)

def _run_migration(env):
        rooms = env['hotel.room'].search([('product_id', '=', False)])
        print(f"Found {len(rooms)} rooms without product_id")
        for room in rooms:
            product = env['product.product'].create({
                'name': f'Dịch vụ phòng {room.name}',
                'type': 'service',
                'list_price': room.price_per_night or 0.0,
                'sale_ok': True,
                'purchase_ok': False,
            })
            room.product_id = product.id
            print(f"Created product for room {room.name}")
        print('Migration completed')


if __name__ == '__main__':
    migrate_rooms()

import os
import odoo
from odoo import api, SUPERUSER_ID


def migrate_room_types(env=None, default_code='STD'):
    if env is None:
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
            _run_migration(env, default_code)
            return
    else:
        _run_migration(env, default_code)

def _run_migration(env, default_code):
        type_mapping = {t.code: t.id for t in env['hotel.room.type'].search([])}
        print(f'Type mapping: {type_mapping}')

        rooms = env['hotel.room'].search([('room_type_id', '=', False)])
        print(f'Found {len(rooms)} rooms to update')

        for room in rooms:
            room_type_id = type_mapping.get(default_code)
            if room_type_id:
                room.room_type_id = room_type_id
                print(f'Updated room {room.name} to {default_code}')
            else:
                print(f'No default room type ({default_code}) found; skipping {room.name}')

        print('Migration completed and committed')


if __name__ == '__main__':
    migrate_room_types()

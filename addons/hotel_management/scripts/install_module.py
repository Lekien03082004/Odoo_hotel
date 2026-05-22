import os
import odoo
from odoo import api, SUPERUSER_ID

odoo.tools.config.parse_config([
    '-c', '/etc/odoo/odoo.conf',
    '-d', os.environ.get('DB_NAME', 'postgres'),
    '--db_host', os.environ.get('DB_HOST', 'db'),
    '--db_user', os.environ.get('DB_USER', 'odoo'),
    '--db_password', os.environ.get('DB_PASSWORD', 'odoo'),
])

registry = odoo.registry(odoo.tools.config['db_name'])
with registry.cursor() as cr:
    env = api.Environment(cr, SUPERUSER_ID, {})
    mod = env['ir.module.module'].search([('name', '=', 'hotel_management')], limit=1)
    if not mod:
        print('Module not found in module list')
    else:
        print('Attempting install for', mod.name, 'current state:', mod.state)
        try:
            mod.button_immediate_install()
            print('Install triggered')
        except Exception as e:
            print('Install failed:', e)

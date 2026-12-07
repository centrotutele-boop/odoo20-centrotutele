"""Aggiornamento 20.0.1.0.1: iniziali maiuscole su nomi e cognomi e numeri di telefono nel formato internazionale per le anagrafiche esistenti."""
import logging
import re

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)
E164 = re.compile(r'^\+\d{8,15}$')


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    from odoo.addons.ct_anagrafe.models import maiuscole
    from odoo.addons.ct_contatti.models.partner import clean_phone
    partners = env['res.partner'].with_context(active_test=False, tracking_disable=True).search([('type', '=', 'contact')])
    fixed_names = fixed_phones = 0
    for p in partners:
        vals = {}
        for f in ('ct_first_name', 'ct_last_name'):
            if p[f] and maiuscole(p[f]) != p[f]:
                vals[f] = maiuscole(p[f])
        for f in ('phone', 'ct_mobile', 'ct_mobile2', 'ct_mobile3'):
            value = p[f]
            if value and not E164.match(value) and ';ext=' not in value:
                try:
                    vals[f] = clean_phone(value, p.country_id.code or 'IT', f != 'phone')
                except Exception:  # noqa: BLE001
                    _logger.warning('Anagrafica %s: numero %s non riconosciuto, lasciato invariato', p.id, f)
        if not vals:
            continue
        try:
            with env.cr.savepoint():
                p.write(vals)
            fixed_names += any(k.startswith('ct_') and 'name' in k for k in vals)
            fixed_phones += any(k in vals for k in ('phone', 'ct_mobile', 'ct_mobile2', 'ct_mobile3'))
        except Exception:  # noqa: BLE001
            _logger.warning('Anagrafica %s: correzione non applicata', p.id)
    _logger.info('ct_anagrafe: corretti nomi su %s anagrafiche e numeri su %s', fixed_names, fixed_phones)

from odoo import _, api, fields, models
from .codice_fiscale import calcola, sesso_da_codice
from odoo.addons.ct_contatti.models.partner import PHONES, clean_phone
import re
from odoo.addons.ct_pratiche.models.pratica import CLOSED

CT_INTERNAL = 'base.group_user_regular,base.group_partner_manager,base.group_system'
def maiuscole(value):
    """Iniziale maiuscola per ogni parola, anche dopo apostrofo e trattino: d'ANGELO -> D'Angelo, de luca -> De Luca."""
    if not value:
        return value
    parts = re.split(r"([\s'’\-]+)", ' '.join(value.split()))
    return ''.join(p[:1].upper() + p[1:].lower() if p and p[0].isalpha() else p for p in parts)


FONTI = [
    ('passaparola', 'Passaparola'), ('sportello', 'Sportello / di passaggio'), ('google', 'Google / sito web'),
    ('social', 'Facebook / Instagram'), ('whatsapp', 'WhatsApp'), ('convenzione', 'Convenzione / punto di raccolta'),
    ('caf', 'CAF / Patronato'), ('cliente', 'Già cliente'), ('altro', 'Altro'),
]


class Partner(models.Model):
    _inherit = 'res.partner'

    ct_is_client = fields.Boolean('Cliente Centro Tutele', groups=CT_INTERNAL, tracking=True,
                                  help='Si attiva da solo quando si apre la prima pratica.')
    ct_sesso = fields.Selection([('M', 'Maschio'), ('F', 'Femmina')], string='Sesso', groups=CT_INTERNAL)
    ct_cf_note = fields.Char(groups=CT_INTERNAL)
    ct_professione = fields.Char('Professione', groups=CT_INTERNAL)
    ct_ente_pensionistico = fields.Char('Ente pensionistico', groups=CT_INTERNAL)
    ct_fonte = fields.Selection(FONTI, string='Come ci ha conosciuto', groups=CT_INTERNAL)
    ct_operatore_id = fields.Many2one('res.users', string='Operatore di riferimento', groups=CT_INTERNAL,
                                      domain=[('share', '=', False)])
    ct_privacy_date = fields.Date('Privacy firmata il', groups=CT_INTERNAL, tracking=True)
    ct_missing = fields.Char('Dati mancanti', compute='_compute_ct_missing', store=True, groups=CT_INTERNAL)
    ct_pratica_open_count = fields.Integer('Pratiche aperte', compute='_compute_ct_pratica_open', groups=CT_INTERNAL)

    @api.depends('ct_contact_kind', 'is_company', 'ct_fiscal_code', 'vat', 'ct_birth_date', 'ct_birth_place',
                 'street', 'city', 'zip', 'phone', 'ct_mobile', 'email', 'ct_pec', 'ct_privacy_date')
    def _compute_ct_missing(self):
        for p in self:
            p.ct_missing = ', '.join(p._ct_missing_list())

    def _ct_missing_list(self):
        self.ensure_one()
        p = self.sudo()
        missing = []
        if p.is_company:
            if not (p.vat or p.ct_fiscal_code):
                missing.append(_('partita IVA o codice fiscale'))
            if not (p.street and p.city):
                missing.append(_('sede'))
        else:
            if not p.ct_fiscal_code:
                missing.append(_('codice fiscale'))
            if not p.ct_birth_date:
                missing.append(_('data di nascita'))
            if not p.ct_birth_place:
                missing.append(_('luogo di nascita'))
            if not (p.street and p.city and p.zip):
                missing.append(_('residenza'))
        if not (p.phone or p.ct_mobile or p.email or p.ct_pec):
            missing.append(_('almeno un recapito'))
        if not p.ct_privacy_date:
            missing.append(_('privacy firmata'))
        return missing

    @api.depends('ct_pratica_ids.stage')
    def _compute_ct_pratica_open(self):
        data = dict(self.env['ct.pratica']._read_group([('partner_id', 'in', self.ids), ('stage', 'not in', sorted(CLOSED))], ['partner_id'], ['__count']))
        for p in self:
            p.ct_pratica_open_count = data.get(p, 0)

    @api.onchange('ct_first_name', 'ct_last_name')
    def _onchange_ct_maiuscole(self):
        for f in ('ct_first_name', 'ct_last_name'):
            if self[f] and maiuscole(self[f]) != self[f]:
                self[f] = maiuscole(self[f])

    @api.onchange('phone', 'ct_mobile', 'ct_mobile2', 'ct_mobile3')
    def _onchange_ct_telefoni(self):
        country = self.country_id.code or 'IT'
        for f in ('phone', 'ct_mobile', 'ct_mobile2', 'ct_mobile3'):
            value = self[f]
            if not value:
                continue
            try:
                clean = clean_phone(value, country, f != 'phone')
            except Exception as e:  # noqa: BLE001 - messaggio mostrato all'operatore
                label = self._fields[f].string
                return {'warning': {'title': _('Numero da controllare'), 'message': f'{label}: {e}'}}
            if clean != value:
                self[f] = clean

    @api.model
    def _ct_normalize_values(self, vals, rec=None):
        vals = dict(vals)
        for f in ('ct_first_name', 'ct_last_name'):
            if vals.get(f):
                vals[f] = maiuscole(vals[f])
        return super()._ct_normalize_values(vals, rec)

    @api.onchange('ct_fiscal_code')
    def _onchange_ct_cf_sesso(self):
        sesso = sesso_da_codice((self.ct_fiscal_code or '').strip().upper())
        if sesso:
            self.ct_sesso = sesso

    @api.onchange('ct_last_name', 'ct_first_name', 'ct_sesso', 'ct_birth_date', 'ct_birth_place', 'ct_birth_province')
    def _onchange_ct_calcola_cf(self):
        if self.is_company or self.ct_fiscal_code:
            return
        code, msg = calcola(self.ct_last_name, self.ct_first_name, self.ct_sesso, self.ct_birth_date, self.ct_birth_place, self.ct_birth_province)
        if code:
            self.ct_fiscal_code = code
            self.ct_cf_note = _('Codice fiscale calcolato dai dati anagrafici: verificalo sul documento (in caso di omocodia è diverso).')
        else:
            self.ct_cf_note = msg or False

    @api.model
    def _ct_completa_sesso(self, vals):
        if vals.get('ct_fiscal_code') and not vals.get('ct_sesso'):
            sesso = sesso_da_codice(vals['ct_fiscal_code'].strip().upper())
            if sesso:
                vals['ct_sesso'] = sesso
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._ct_completa_sesso(dict(v)) for v in vals_list])

    def write(self, vals):
        if vals.get('ct_fiscal_code') and 'ct_sesso' not in vals:
            vals = self._ct_completa_sesso(dict(vals))
        return super().write(vals)

    def action_ct_nuova_pratica(self):
        self.ensure_one()
        self.check_access('read')
        return {
            'type': 'ir.actions.act_window', 'name': _('Nuova pratica'), 'res_model': 'ct.nuova.pratica',
            'view_mode': 'form', 'target': 'new',
            'context': {'default_partner_id': self.id},
        }


class Pratica(models.Model):
    _inherit = 'ct.pratica'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records.partner_id.sudo().filtered(lambda p: not p.ct_is_client).write({'ct_is_client': True})
        return records

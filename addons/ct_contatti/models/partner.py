import json
from datetime import date
from functools import lru_cache
from pathlib import Path
import re

import phonenumbers
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import email_normalize
from stdnum.exceptions import ValidationError as NumberError
from stdnum.it import codicefiscale as cf, iva


RELATIONS = [('figlio','Figlio'),('figlia','Figlia'),('moglie','Moglie'),('marito','Marito'),('compagno','Compagno/a'),('amico','Amico/a'),('ex','EX'),('tutore','Tutore'),('collega','Collega'),('vicino','Vicino/a')]
EMPLOYMENT = [('pensionato','Pensionato'),('dip_pubblico','Dip. Pubblico'),('dip_privato_big','Dip. Privato Big'),('dip_privato','Dip. Privato'),('disoccupato','Disoccupato'),('naspi','NASpI')]
KINDS = [('pubblico','Pubblico'),('privato','Privato')]
HOMO = str.maketrans('LMNPQRSTUV','0123456789')
PHONES = {'phone','ct_mobile','ct_mobile2','ct_mobile3'}
CT_INTERNAL = 'base.group_user_regular,base.group_partner_manager,base.group_system'


@lru_cache(maxsize=1)
def places():
    p = Path(__file__).resolve().parents[1] / 'data' / 'belfiore.json'
    return json.loads(p.read_text(encoding='utf-8'))


def clean_text(value):
    return ' '.join((value or '').split()) or False


def clean_cf(value):
    if not value:
        return False
    try:
        return cf.validate(re.sub(r'\s+', '', value).upper())
    except NumberError:
        raise ValidationError(_('Codice fiscale non valido: controlla formato e carattere di controllo.')) from None


def birth_details(value, today):
    if not value or len(value) != 16:
        return [], None
    loc = value[11] + value[12:15].translate(HOMO)
    dates = set()
    for first in range((today.year-120)//100*100, today.year//100*100+1, 100):
        try:
            candidate = cf.get_birth_date(value, minyear=first)
            if today.year-120 <= candidate.year and candidate <= today:
                dates.add(candidate)
        except NumberError:
            pass
    return sorted(dates), places().get(loc)


def clean_email(value):
    if not value or not value.strip():
        return False
    value = value.strip()
    if re.search(r'[\s,;<>]',value) or not (normalized := email_normalize(value, strict=True)):
        raise ValidationError(_('Inserisci un solo indirizzo email o PEC valido, senza nominativo.'))
    return normalized


def clean_phone(value, country, mobile):
    if not value or not value.strip():
        return False
    try:
        number = phonenumbers.parse(value, country)
        if not phonenumbers.is_valid_number(number) or (mobile and (number.extension or phonenumbers.number_type(number) not in (phonenumbers.PhoneNumberType.MOBILE, phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE))):
            raise ValueError
    except (ValueError, phonenumbers.NumberParseException):
        raise ValidationError(_('Numero non valido: controlla il tipo di recapito e il prefisso internazionale.')) from None
    if number.extension:
        return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.RFC3966).removeprefix('tel:')
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


class ResPartner(models.Model):
    _inherit = 'res.partner'

    ct_contact_kind = fields.Selection([('persona','Persona fisica'),('azienda','Azienda')], string='Tipo anagrafica', groups=CT_INTERNAL)

    @api.depends('has_vat','commercial_partner_id','ct_contact_kind')
    def _compute_is_company(self):
        explicit = self.sudo().filtered('ct_contact_kind').with_env(self.env)
        super(ResPartner, self - explicit)._compute_is_company()
        for partner in explicit:
            partner.is_company = partner.sudo().ct_contact_kind == 'azienda'

    ct_first_name = fields.Char('Nome', groups=CT_INTERNAL)
    ct_last_name = fields.Char('Cognome', groups=CT_INTERNAL)
    ct_fiscal_code = fields.Char('Codice fiscale', index=True, groups=CT_INTERNAL)
    ct_birth_date = fields.Date('Data di nascita', groups=CT_INTERNAL)
    ct_birth_place = fields.Char('Luogo di nascita', groups=CT_INTERNAL)
    ct_birth_province = fields.Char('Provincia di nascita', size=2, groups=CT_INTERNAL)
    ct_birth_note = fields.Char(compute='_compute_ct_birth_note', groups=CT_INTERNAL)
    ct_mobile = fields.Char('Cellulare', groups=CT_INTERNAL)
    ct_mobile2 = fields.Char('Cellulare 2', groups=CT_INTERNAL)
    ct_mobile3 = fields.Char('Cellulare 3', groups=CT_INTERNAL)
    ct_pec = fields.Char('PEC', groups=CT_INTERNAL)
    ct_relationship_ids = fields.One2many('ct.contatto.relazione','partner_id',string='Anagrafiche collegate',copy=False, groups=CT_INTERNAL)
    ct_employment = fields.Selection(EMPLOYMENT,string='Tipologia di lavoro', groups=CT_INTERNAL)
    ct_employer_id = fields.Many2one('res.partner',string='Datore di lavoro',domain=[('is_company','=',True),('type','=','contact')],ondelete='set null', groups=CT_INTERNAL)
    ct_employer_kind = fields.Selection(KINDS,string='Tipologia (pubblico / privato)', groups=CT_INTERNAL)
    ct_referee_id = fields.Many2one('res.partner',string='Referente',ondelete='set null', groups=CT_INTERNAL)
    ct_employer_name = fields.Char(related='ct_employer_id.name',string='Denominazione datore',compute_sudo=False, groups=CT_INTERNAL)
    ct_employer_kind_view = fields.Selection(related='ct_employer_id.ct_employer_kind',string='Tipologia',compute_sudo=False, groups=CT_INTERNAL)
    ct_employer_vat = fields.Char(related='ct_employer_id.vat',string='Partita IVA datore',compute_sudo=False, groups=CT_INTERNAL)
    ct_employer_cf = fields.Char(related='ct_employer_id.ct_fiscal_code',string='Codice fiscale datore',compute_sudo=False, groups=CT_INTERNAL)
    ct_employer_pec = fields.Char(related='ct_employer_id.ct_pec',string='PEC datore',compute_sudo=False, groups=CT_INTERNAL)
    ct_employer_email = fields.Char(related='ct_employer_id.email',string='Email datore',compute_sudo=False, groups=CT_INTERNAL)
    ct_employer_phone = fields.Char(related='ct_employer_id.phone',string='Telefono datore',compute_sudo=False, groups=CT_INTERNAL)
    ct_referee_name = fields.Char(related='ct_employer_id.ct_referee_id.name',string='Nominativo referente',compute_sudo=False, groups=CT_INTERNAL)
    ct_referee_phone = fields.Char(compute='_compute_ct_referee_phone',string='Telefono referente', groups=CT_INTERNAL)
    ct_referee_email = fields.Char(related='ct_employer_id.ct_referee_id.email',string='Email referente',compute_sudo=False, groups=CT_INTERNAL)
    ct_referee_pec = fields.Char(related='ct_employer_id.ct_referee_id.ct_pec',string='PEC referente',compute_sudo=False, groups=CT_INTERNAL)

    @api.depends('ct_employer_id.ct_referee_id.phone','ct_employer_id.ct_referee_id.ct_mobile')
    def _compute_ct_referee_phone(self):
        for partner in self:
            referee = partner.ct_employer_id.ct_referee_id
            partner.ct_referee_phone = referee.phone or referee.ct_mobile

    @api.depends('ct_fiscal_code','ct_birth_date','ct_birth_place','ct_birth_province','is_company')
    def _compute_ct_birth_note(self):
        for r in self:
            notes = []
            if r.ct_fiscal_code and not r.is_company:
                try:
                    dates, location = birth_details(clean_cf(r.ct_fiscal_code), fields.Date.context_today(r))
                    if not r.ct_birth_date and len(dates) != 1:
                        notes.append(_('La data completa non è determinabile dal codice fiscale: inseriscila dal documento.'))
                    if not location and not r.ct_birth_place:
                        notes.append(_('Il luogo non è determinabile dall’archivio: inseriscilo dal documento.'))
                    if location and location[2]=='soppresso' and not r.ct_birth_province:
                        notes.append(_('Comune soppresso: verifica la provincia storica sul documento.'))
                    if location and location[2]=='estero':
                        notes.append(_('Per la nascita all’estero il codice fiscale indica lo Stato, non la città.'))
                except ValidationError:
                    notes.append(_('Codice fiscale non valido.'))
            r.ct_birth_note = ' '.join(notes) or False

    @api.onchange('ct_first_name','ct_last_name')
    def _onchange_ct_names(self):
        if not self.is_company and self.type=='contact':
            name = clean_text(f'{self.ct_last_name or ""} {self.ct_first_name or ""}')
            if name:
                self.name = name

    @api.onchange('ct_fiscal_code')
    def _onchange_ct_cf(self):
        if not self.ct_fiscal_code:
            return
        try:
            self.ct_fiscal_code = clean_cf(self.ct_fiscal_code)
        except ValidationError as e:
            return {'warning': {'title': _('Codice fiscale'), 'message': str(e)}}
        if not self.is_company and len(self.ct_fiscal_code)==16:
            dates, location = birth_details(self.ct_fiscal_code, fields.Date.context_today(self))
            if self.ct_birth_date not in dates:
                self.ct_birth_date = dates[0] if len(dates)==1 else False
            if location:
                self.ct_birth_place, self.ct_birth_province = location[:2]

    @api.model
    def _ct_normalize_values(self, vals, rec=None):
        vals = dict(vals)
        explicit_kind = vals.get('ct_contact_kind')
        if 'ct_contact_kind' not in vals:
            if 'is_company' in vals:
                explicit_kind = 'azienda' if vals['is_company'] else 'persona'
            elif not rec:
                explicit_kind = 'persona' if vals.get('parent_id') or self.env.context.get('default_parent_id') else self.env.context.get('default_ct_contact_kind')
            if explicit_kind:
                vals['ct_contact_kind'] = explicit_kind
        if explicit_kind:
            vals.pop('is_company', None)
        company = explicit_kind == 'azienda' if explicit_kind else (rec.is_company if rec else self.env.context.get('default_is_company', False))
        kind = vals.get('type', rec.type if rec else self.env.context.get('default_type','contact'))
        if 'country_id' in vals:
            country = self.env['res.country'].browse(vals['country_id']).code
        else:
            country = rec.country_id.code if rec else self.env['res.country'].browse(self.env.context.get('default_country_id')).code
        for key in ('ct_first_name','ct_last_name','ct_birth_place'):
            if key in vals: vals[key] = clean_text(vals[key])
        if not company and kind=='contact' and {'ct_first_name','ct_last_name','name'} & vals.keys():
            last = vals.get('ct_last_name', rec.sudo().ct_last_name if rec else False)
            first = vals.get('ct_first_name', rec.sudo().ct_first_name if rec else False)
            if first or last:
                vals['name'] = clean_text(f'{last or ""} {first or ""}')
        if kind=='contact':
            for key in PHONES & vals.keys():
                vals[key] = clean_phone(vals[key],country or 'IT',key!='phone')
            for key in {'email','ct_pec'} & vals.keys():
                vals[key] = clean_email(vals[key])
        if 'ct_fiscal_code' in vals:
            code = vals['ct_fiscal_code'] = clean_cf(vals['ct_fiscal_code'])
            if company and code and len(code) != 11:
                raise ValidationError(_('Per un’azienda inserisci un codice fiscale italiano di 11 cifre.'))
            if not company and code and len(code)==16:
                dates, location = birth_details(code, fields.Date.context_today(self))
                if 'ct_birth_date' not in vals:
                    current = rec.ct_birth_date if rec else False
                    if current in dates:
                        vals['ct_birth_date'] = current
                    else:
                        vals['ct_birth_date'] = dates[0] if len(dates)==1 else False
                if location:
                    vals.setdefault('ct_birth_place',location[0])
                    vals.setdefault('ct_birth_province',location[1] or False)
        if 'ct_birth_province' in vals:
            province = (vals['ct_birth_province'] or '').strip().upper()
            if province and not re.fullmatch('[A-Z]{2}',province):
                raise ValidationError(_('Inserisci una sigla provinciale di due lettere.'))
            vals['ct_birth_province'] = province or False
        if company and vals.get('vat'):
            vat = re.sub(r'\s+', '', vals['vat']).upper()
            if country=='IT' or vat.startswith('IT') or re.fullmatch(r'\d{11}',vat):
                try:
                    vat = 'IT' + iva.validate(vat)
                except NumberError:
                    raise ValidationError(_('Partita IVA italiana non valida.')) from None
            vals['vat'] = vat
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._ct_normalize_values(vals) for vals in vals_list])

    def write(self, vals):
        relevant = {'name','is_company','ct_contact_kind','ct_first_name','ct_last_name','ct_fiscal_code','ct_birth_place','ct_birth_province','ct_pec','email','vat'} | PHONES
        if not relevant & vals.keys():
            return super().write(vals)
        for rec in self:
            super(ResPartner, rec).write(self._ct_normalize_values(vals, rec))
        return True

    @api.constrains('ct_fiscal_code','ct_birth_date','is_company','ct_contact_kind')
    def _check_ct_birth_date(self):
        for rec in self.sudo():
            if rec.is_company and rec.ct_fiscal_code and len(rec.ct_fiscal_code)!=11:
                raise ValidationError(_('Il codice fiscale aziendale deve essere di 11 cifre.'))
            if rec.is_company or not rec.ct_birth_date:
                continue
            today = fields.Date.context_today(rec)
            if rec.ct_birth_date > today:
                raise ValidationError(_('La nascita non può essere futura.'))
            if rec.ct_fiscal_code and len(rec.ct_fiscal_code)==16:
                try:
                    date_from_code = cf.get_birth_date(rec.ct_fiscal_code, minyear=rec.ct_birth_date.year)
                except NumberError:
                    date_from_code = None
                if rec.ct_birth_date != date_from_code:
                    raise ValidationError(_('Data di nascita non coerente con il codice fiscale.'))

    @api.constrains('ct_employer_id','ct_referee_id','is_company','ct_contact_kind','type','parent_id')
    def _check_ct_roles(self):
        for r in self.sudo():
            e, ref = r.ct_employer_id, r.ct_referee_id
            if e and (r.is_company or r.type!='contact' or not e.is_company or e.type!='contact'):
                raise ValidationError(_('Il datore di lavoro deve essere una scheda azienda collegata a una persona fisica.'))
            if ref and (not r.is_company or r.type!='contact' or ref.is_company or ref.type!='contact' or ref.parent_id!=r):
                raise ValidationError(_('Seleziona un referente persona fisica tra i contatti dell’azienda.'))
            if r.is_company or r.type!='contact':
                if self.env['ct.contatto.relazione'].sudo().search_count(['|',('partner_id','=',r.id),('related_partner_id','=',r.id)]):
                    raise ValidationError(_('Rimuovi prima le relazioni con altre persone fisiche.'))
            if (not r.is_company or r.type!='contact') and self.sudo().search_count([('ct_employer_id','=',r.id)]):
                raise ValidationError(_('Questa anagrafica è già utilizzata come datore di lavoro.'))
            ref_users = self.sudo().search([('ct_referee_id','=',r.id)])
            if ref_users and (r.is_company or r.type!='contact' or any(a!=r.sudo().parent_id for a in ref_users)):
                raise ValidationError(_('Rimuovi prima il collegamento come referente aziendale.'))


class PartnerRelation(models.Model):
    _name = 'ct.contatto.relazione'
    _description = 'Relazione tra persone fisiche'
    _rec_name = 'related_partner_id'

    partner_id = fields.Many2one('res.partner',required=True,ondelete='cascade',index=True)
    related_partner_id = fields.Many2one('res.partner',string='Persona collegata',required=True,ondelete='cascade',domain=[('is_company','=',False),('type','=','contact')])
    relationship = fields.Selection(RELATIONS,string='Rapporto con questa anagrafica',required=True)
    _uniq = models.Constraint('UNIQUE(partner_id, related_partner_id, relationship)', 'Il collegamento con questo rapporto esiste già.')

    @api.constrains('partner_id','related_partner_id')
    def _check_people(self):
        for rel in self:
            rel.partner_id.check_access('write')
            rel.related_partner_id.check_access('read')
            if rel.partner_id == rel.related_partner_id or any(p.is_company or p.type!='contact' for p in (rel.partner_id,rel.related_partner_id)):
                raise ValidationError(_('Collega due persone fisiche distinte.'))

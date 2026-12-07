import re
from datetime import timedelta

import phonenumbers
from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

CANALI = [
    ('whatsapp', 'WhatsApp'), ('instagram', 'Instagram'), ('facebook', 'Facebook'), ('email', 'Email'), ('pec', 'PEC'),
    ('telefono', 'Telefono'), ('sportello', 'Sportello'), ('sito', 'Sito web'), ('passaparola', 'Passaparola'), ('altro', 'Altro'),
]
# Canale della richiesta -> "Come ci ha conosciuto" dell'anagrafica
FONTE = {'whatsapp': 'whatsapp', 'instagram': 'social', 'facebook': 'social', 'sito': 'google', 'sportello': 'sportello',
         'passaparola': 'passaparola', 'email': 'altro', 'pec': 'altro', 'telefono': 'altro', 'altro': 'altro'}
GIORNI_DOPPIONE = 30


def norm_phone(value):
    if not value:
        return False
    try:
        n = phonenumbers.parse(value, 'IT')
    except phonenumbers.NumberParseException:
        return False
    return phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164) if phonenumbers.is_valid_number(n) else False


def norm_email(value):
    value = (value or '').strip().lower()
    return value if re.fullmatch(r'[^\s@<>,;]+@[^\s@<>,;]+\.[^\s@<>,;]+', value) else False


class Lead(models.Model):
    _inherit = 'crm.lead'

    ct_canale = fields.Selection(CANALI, string='Canale', tracking=True)
    ct_service = fields.Selection(selection='_selection_ct_service', string='Prodotto richiesto', tracking=True)
    ct_riferimento = fields.Char('Riferimento esterno', index=True, copy=False,
                                 help='Identificativo della conversazione o del messaggio di origine (es. chat WhatsApp), usato da Hermes per non creare doppioni.')
    ct_pratica_id = fields.Many2one('ct.pratica', string='Pratica aperta', copy=False, readonly=True)

    @api.model
    def _selection_ct_service(self):
        return self.env['ct.pratica'].fields_get(['service'], attributes=['selection'])['service']['selection']

    # ---------- dal contatto alla pratica
    def _ct_partner(self):
        """Cliente della richiesta: quello collegato, uno già in rubrica con lo stesso cellulare o email, oppure uno nuovo."""
        self.ensure_one()
        if self.partner_id:
            return self.partner_id
        partner = self.env['res.partner']._ct_find_by_contact(self.phone, self.email_from)
        if not partner:
            name = (self.contact_name or self.partner_name or self.name or '').strip()
            if not name:
                raise UserError(_('Indica il nome del contatto prima di aprire la pratica.'))
            vals = {'name': name, 'type': 'contact', 'ct_fonte': FONTE.get(self.ct_canale or '', False)}
            phone, email = norm_phone(self.phone), norm_email(self.email_from)
            if phone:
                vals['ct_mobile' if phonenumbers.number_type(phonenumbers.parse(phone)) in (phonenumbers.PhoneNumberType.MOBILE, phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE) else 'phone'] = phone
            if email:
                vals['email'] = email
            partner = self.env['res.partner'].create(vals)
        self.partner_id = partner
        return partner

    def action_ct_apri_pratica(self):
        self.ensure_one()
        if self.ct_pratica_id:
            return {'type': 'ir.actions.act_window', 'res_model': 'ct.pratica', 'res_id': self.ct_pratica_id.id, 'view_mode': 'form', 'views': [(False, 'form')]}
        partner = self._ct_partner()
        action = partner.action_ct_nuova_pratica()
        ctx = dict(action['context'], default_lead_id=self.id)
        if self.ct_service:
            ctx['default_service'] = self.ct_service
        action['context'] = ctx
        return action

    # ---------- ingresso per Hermes (XML-RPC)
    @api.model
    def ct_ricevi_contatto(self, nome, telefono=None, email=None, canale=None, servizio=None, messaggio=None, riferimento=None):
        """Registra un contatto in arrivo da Hermes senza creare doppioni.

        Ordine di ricerca: stesso riferimento esterno; richiesta aperta con lo stesso telefono o email negli ultimi 30 giorni.
        Se la trova, aggiunge il messaggio come nota; altrimenti crea una nuova richiesta, collegata al cliente se è già in rubrica.
        Non invia nulla al contatto. Restituisce {'lead_id', 'partner_id', 'nuova'}.
        """
        if canale and canale not in dict(CANALI):
            raise ValidationError(_('Canale non previsto: %s', canale))
        if servizio and servizio not in dict(self._selection_ct_service()):
            raise ValidationError(_('Prodotto non previsto: %s', servizio))
        phone, mail = norm_phone(telefono), norm_email(email)
        lead = self.browse()
        if riferimento:
            lead = self.search([('ct_riferimento', '=', riferimento)], limit=1)
        if not lead and (phone or mail):
            since = fields.Datetime.now() - timedelta(days=GIORNI_DOPPIONE)
            domain = [('active', '=', True), ('probability', '<', 100), ('create_date', '>=', since)]
            contact = []
            if phone:
                contact.append(['|', ('phone_sanitized', '=', phone), ('phone', '=', phone)])
            if mail:
                contact.append([('email_from', '=ilike', mail)])
            lead = self.search(domain + (['|'] + contact[0] + contact[1] if len(contact) == 2 else contact[0]), order='id desc', limit=1)
        new = not lead
        if new:
            partner = self.env['res.partner']._ct_find_by_contact(phone, mail)
            label = dict(self._selection_ct_service()).get(servizio) if servizio else _('Richiesta')
            lead = self.create({
                'name': f"{label} · {nome or phone or mail}", 'type': 'lead', 'contact_name': nome,
                'phone': phone or telefono, 'email_from': mail or email, 'partner_id': partner.id,
                'ct_canale': canale, 'ct_service': servizio, 'ct_riferimento': riferimento, 'user_id': False,
            })
        else:
            if servizio and not lead.ct_service:
                lead.ct_service = servizio
            if riferimento and not lead.ct_riferimento:
                lead.ct_riferimento = riferimento
        if messaggio:
            head = dict(CANALI).get(canale, _('Messaggio')) if canale else _('Messaggio')
            lead.message_post(body=Markup('<p><b>{}</b></p><p>{}</p>').format(head, messaggio), message_type='comment', subtype_xmlid='mail.mt_note')
        return {'lead_id': lead.id, 'partner_id': lead.partner_id.id or False, 'nuova': new}


class Partner(models.Model):
    _inherit = 'res.partner'

    @api.model
    def _ct_find_by_contact(self, phone=None, email=None):
        phone, email = norm_phone(phone), norm_email(email)
        P = self.sudo()
        if phone:
            hit = P.search(['|', '|', '|', ('ct_mobile', '=', phone), ('phone', '=', phone), ('ct_mobile2', '=', phone), ('ct_mobile3', '=', phone)], limit=2)
            if len(hit) == 1:
                return self.browse(hit.id)
        if email:
            hit = P.search(['|', ('email', '=ilike', email), ('ct_pec', '=ilike', email)], limit=2)
            if len(hit) == 1:
                return self.browse(hit.id)
        return self.browse()


class NuovaPratica(models.TransientModel):
    _inherit = 'ct.nuova.pratica'

    lead_id = fields.Many2one('crm.lead', string='Richiesta di origine', readonly=True)

    def action_create(self):
        res = super().action_create()
        if self.lead_id and res.get('res_id'):
            case = self.env['ct.pratica'].browse(res['res_id'])
            self.lead_id.write({'ct_pratica_id': case.id})
            if self.lead_id.probability < 100:
                self.lead_id.action_set_won()
            case.message_post(body=_('Pratica aperta dalla richiesta “%s”.', self.lead_id.name), subtype_xmlid='mail.mt_note')
            for message in self.lead_id.message_ids.filtered(lambda m: m.body and m.message_type in ('comment', 'email')).sorted('date'):
                case.message_post(body=message.body, subtype_xmlid='mail.mt_note')
        return res


AMCO_DI = [('no', 'Non opposto'), ('altri_motivi', 'Opposto per motivi diversi dalle clausole'), ('clausole', 'Opposto anche sulle clausole')]
AMCO_GIUDIZIO = [('in_corso', 'Opposizione in corso'), ('giudicato', 'Chiuso con sentenza passata in giudicato'),
                 ('abbandonato', 'Abbandonato (es. transazione poi inadempiuta)'), ('non_opposto', 'Decreto non opposto, divenuto esecutivo')]
SI_NO = [('si', 'Sì'), ('no', 'No'), ('da_verificare', 'Da verificare')]


class Pratica(models.Model):
    _inherit = 'ct.pratica'

    ct_lead_ids = fields.One2many('crm.lead', 'ct_pratica_id', string='Richieste di origine')
    # Screening clausole abusive: domande dello schema §5 del file di conoscenza AMCO (19/11/2026)
    ct_amco_di = fields.Selection(AMCO_DI, string='Il decreto ingiuntivo è stato opposto?', tracking=True)
    ct_amco_giudizio = fields.Selection(AMCO_GIUDIZIO, string='Com’è finito il giudizio?', tracking=True)
    ct_amco_controllo = fields.Selection(SI_NO, string='Il giudice si è pronunciato sulle clausole del contratto?', tracking=True)
    ct_amco_consumatore = fields.Selection(SI_NO, string='Il debitore o il garante è un consumatore?', tracking=True,
                                           help='Conta la qualità di consumatore, non se la persona lo sapeva al momento dell’opposizione.')
    ct_amco_esecuzione = fields.Boolean('C’è un’esecuzione in corso', tracking=True)
    ct_amco_casa = fields.Boolean('L’esecuzione riguarda la casa familiare', tracking=True)
    ct_amco_esito = fields.Selection([('incompleto', 'Screening da completare'), ('da_valutare', 'Possibile verifica delle clausole abusive: da valutare con un professionista'),
                                      ('non_pertinente', 'Linea non pertinente in base alle risposte')], string='Indicazione', compute='_compute_ct_amco', store=True)
    ct_amco_sospensione = fields.Boolean('Valutare la sospensione dell’esecuzione', compute='_compute_ct_amco', store=True)

    @api.depends('ct_amco_di', 'ct_amco_giudizio', 'ct_amco_controllo', 'ct_amco_consumatore', 'ct_amco_esecuzione', 'ct_amco_casa')
    def _compute_ct_amco(self):
        for rec in self:
            if rec.ct_amco_consumatore == 'no' or rec.ct_amco_controllo == 'si' or rec.ct_amco_di == 'clausole':
                rec.ct_amco_esito = 'non_pertinente'
            elif rec.ct_amco_di and rec.ct_amco_giudizio and rec.ct_amco_controllo and rec.ct_amco_consumatore:
                rec.ct_amco_esito = 'da_valutare'
            else:
                rec.ct_amco_esito = 'incompleto'
            rec.ct_amco_sospensione = bool(rec.ct_amco_esecuzione and rec.ct_amco_casa)

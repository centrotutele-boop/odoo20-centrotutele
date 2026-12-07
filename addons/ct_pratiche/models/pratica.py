from odoo import SUPERUSER_ID, _, api, fields, models
from odoo.exceptions import ValidationError


STAGES = [
    ('nuova', 'Nuova'), ('raccolta', 'Raccolta documenti'),
    ('proposta', 'Proposta inviata'), ('trattativa', 'In trattativa'),
    ('accordo', 'Accordo raggiunto'), ('pagamento', 'In pagamento'),
    ('chiusa_positiva', 'Chiusa positiva'), ('chiusa_negativa', 'Chiusa negativa'),
    ('annullata', 'Annullata'),
]
CLOSED = frozenset({'chiusa_positiva', 'chiusa_negativa', 'annullata'})


class Pratica(models.Model):
    _name = 'ct.pratica'
    _description = 'Pratica Centro Tutele'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char('Titolo', required=True, tracking=True)
    partner_id = fields.Many2one('res.partner', string='Cliente', required=True, ondelete='restrict', index=True, tracking=True)
    creditor_id = fields.Many2one('res.partner', string='Creditore / cessionario', ondelete='restrict', tracking=True)
    service = fields.Selection([('saldo_stralcio', 'Saldo e Stralcio')], string='Servizio', required=True, default='saldo_stralcio', index=True)
    stage = fields.Selection(STAGES, string='Fase', required=True, default='nuova', tracking=True, index=True)
    user_id = fields.Many2one('res.users', string='Assegnatario', required=True, default=lambda self: self.env.user, domain=lambda self: [('all_group_ids', 'in', self.env.ref('base.group_system').ids)], tracking=True)

    @api.constrains('user_id')
    def _check_assignee_access(self):
        for rec in self:
            if rec.user_id.id != SUPERUSER_ID and not rec.user_id.has_group('base.group_system'):
                raise ValidationError(_('Nel pilota, l’assegnatario deve essere un amministratore.'))
    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self.env.company.currency_id)
    contract_ref = fields.Char('N. contratto / rapporto')
    debt_amount = fields.Monetary('Debito residuo', tracking=True)
    offered_amount = fields.Monetary('Importo offerto', tracking=True)
    agreed_amount = fields.Monetary('Importo accordato', tracking=True)
    payment_mode = fields.Selection([('unica', 'Unica soluzione'), ('rateale', 'Rateale')], string='Modalità di pagamento')
    installment_count = fields.Integer('Numero rate')
    proposal_date = fields.Date('Data invio proposta')
    reply_deadline = fields.Date('Scadenza risposta creditore', tracking=True)
    payment_deadline = fields.Date('Scadenza pagamento', tracking=True)
    release_received = fields.Boolean('Liberatoria ricevuta')
    reply_activity_id = fields.Many2one('mail.activity', ondelete='set null', copy=False, readonly=True, groups='base.group_system')
    payment_activity_id = fields.Many2one('mail.activity', ondelete='set null', copy=False, readonly=True, groups='base.group_system')

    @api.constrains('partner_id', 'creditor_id')
    def _check_distinct_creditor(self):
        for rec in self:
            if rec.creditor_id and rec.partner_id == rec.creditor_id:
                raise ValidationError(_('Cliente e creditore devono essere contatti distinti.'))

    @api.model_create_multi
    def create(self, vals_list):
        if any({'reply_activity_id','payment_activity_id'} & vals.keys() for vals in vals_list):
            raise ValidationError(_('Le attività delle scadenze sono gestite automaticamente.'))
        records = super().create(vals_list)
        records._sync_deadlines({'reply_deadline', 'payment_deadline'})
        return records

    def write(self, vals):
        if {'reply_activity_id','payment_activity_id'} & vals.keys():
            raise ValidationError(_('Le attività delle scadenze sono gestite automaticamente.'))
        requested = {'reply_deadline', 'payment_deadline', 'user_id', 'stage'} & vals.keys()
        prior = {case.id: (case.stage, case.user_id.id, case.reply_deadline, case.payment_deadline) for case in self} if requested else {}
        result = super().write(vals)
        for case in self if requested else ():
            stage, user, reply, payment = prior[case.id]
            changed = set()
            if (stage in CLOSED) != (case.stage in CLOSED): changed.add('stage')
            if user != case.user_id.id: changed.add('user_id')
            if reply != case.reply_deadline: changed.add('reply_deadline')
            if payment != case.payment_deadline: changed.add('payment_deadline')
            if changed: case._sync_deadlines(changed)
        return result

    def _sync_deadlines(self, changed):
        for case in self:
            for date_field, activity_field, label in (
                ('reply_deadline', 'reply_activity_id', _('Risposta del creditore')),
                ('payment_deadline', 'payment_activity_id', _('Pagamento accordo')),
            ):
                activity = case[activity_field]
                deadline = case[date_field]
                if case.stage in CLOSED or not deadline:
                    if activity:
                        activity.unlink()
                    continue
                if activity:
                    if activity.date_deadline != deadline or activity.user_id != case.user_id:
                        activity.write({'date_deadline': deadline, 'user_id': case.user_id.id})
                elif changed & {date_field, 'stage'}:
                    activity = case.activity_schedule('mail.mail_activity_data_todo', date_deadline=deadline, summary=label, user_id=case.user_id.id)
                    super(Pratica, case).write({activity_field: activity.id})

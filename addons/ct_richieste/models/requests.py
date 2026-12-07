from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import SQL

from .terms import gdpr_deadline, tub_deadline


def today_it():
    return datetime.now(ZoneInfo('Europe/Rome')).date()


class Pratica(models.Model):
    _inherit = 'ct.pratica'

    ct_pec_request_ids = fields.One2many('ct.richiesta.pec','pratica_id',string='PEC e richieste documentali',copy=False)

    def write(self, vals):
        result=super().write(vals)
        if 'user_id' in vals:
            self.ct_pec_request_ids.request_ids._sync_activities(today_it())
        return result


class Pec(models.Model):
    _name = 'ct.richiesta.pec'
    _description = 'PEC documentale della pratica'

    name = fields.Char('Oggetto o riferimento PEC',required=True)
    pratica_id = fields.Many2one('ct.pratica',string='Pratica',required=True,ondelete='restrict',index=True)
    recipient = fields.Char('Destinatario PEC')
    message_id_ref = fields.Char('Message-ID PEC',index=True,copy=False)
    sent_file = fields.Binary('Messaggio PEC originale',attachment=True,copy=False)
    sent_filename = fields.Char()
    receipt_date = fields.Date('Data di avvenuta consegna (ricevuta)')
    receipt_file = fields.Binary('Ricevuta di avvenuta consegna',attachment=True,copy=False)
    receipt_filename = fields.Char()
    verified_receipt = fields.Date('Ricezione documentata',compute='_compute_verified',store=True)
    request_ids = fields.One2many('ct.richiesta.doc','pec_id',string='Richieste della PEC',copy=False)

    @api.depends('receipt_date','receipt_file')
    def _compute_verified(self):
        for pec in self:
            pec.verified_receipt = pec.receipt_date if pec.receipt_file else False

    @api.constrains('receipt_date')
    def _check_receipt(self):
        if any(pec.receipt_date and pec.receipt_date>today_it() for pec in self):
            raise ValidationError(_('La data di consegna non può essere futura.'))

    def write(self, vals):
        result=super().write(vals)
        if {'receipt_date','receipt_file','pratica_id'} & vals.keys():
            self.request_ids._sync_activities(today_it())
        return result


class Richiesta(models.Model):
    _name = 'ct.richiesta.doc'
    _description = 'Scadenza richiesta documentale'
    _inherit = ['mail.thread','mail.activity.mixin']
    _rec_name = 'kind'
    _order = 'effective_due asc, id desc'

    pec_id = fields.Many2one('ct.richiesta.pec',string='PEC',required=True,ondelete='restrict',index=True)
    pratica_id = fields.Many2one(related='pec_id.pratica_id',string='Pratica',store=True,index=True,compute_sudo=False)
    received = fields.Date(related='pec_id.verified_receipt',string='Data di ricezione',store=True)
    kind = fields.Selection([('tub','Art. 119, comma 4, TUB'),('gdpr','Art. 15 GDPR')],string='Tipo di richiesta',required=True,tracking=True)
    fulfilment = fields.Selection([('none','Assente'),('partial','Parziale'),('complete','Completa')],string='Consegna',required=True,default='none',tracking=True)
    completed_date = fields.Date('Data completamento',tracking=True)
    response_notes = fields.Text('Note su risposta e documenti mancanti')
    promised_date = fields.Date('Data promessa dalla banca',tracking=True)
    bank_reason = fields.Text('Motivazione del ritardo della banca')
    reminder_early = fields.Integer('Primo avviso (giorni)',default=60)
    reminder_late = fields.Integer('Secondo avviso (giorni)',default=80)
    extension_months = fields.Selection([('1','1 mese aggiuntivo'),('2','2 mesi aggiuntivi')],string='Proroga richiesta',tracking=True)
    extension_notice = fields.Date('Data comunicazione della proroga',tracking=True)
    extension_basis = fields.Selection([('complexity','Complessità'),('volume','Numero di richieste'),('both','Complessità e numero')],string='Presupposto della proroga')
    extension_reason = fields.Text('Motivazione comunicata')
    claimed_due = fields.Date('Nuova data comunicata (se indicata)')
    extra_holiday = fields.Date('Festività ulteriore applicabile',help='Solo se legalmente applicabile nel luogo di adempimento; i festivi nazionali italiani sono già inclusi.')
    original_due = fields.Date('Scadenza originaria',compute='_compute_terms',store=True,index=True)
    extended_due = fields.Date('Scadenza prorogata',compute='_compute_terms',store=True)
    effective_due = fields.Date('Scadenza applicabile',compute='_compute_terms',store=True,index=True)
    extension_state = fields.Selection([('none','Non comunicata'),('incomplete','Dati incompleti / incoerenti'),('late','Tardiva: non applicata'),('valid','In termine: applicata')],string='Esito proroga',compute='_compute_terms',store=True)
    situation = fields.Selection([('verify','Data di ricezione da verificare'),('waiting','In attesa'),('partial','Risposta parziale'),('overdue','Scaduta'),('complete','Completata')],string='Stato scadenza',compute='_compute_situation')
    early_activity_id = fields.Many2one('mail.activity',copy=False,readonly=True,ondelete='set null')
    late_activity_id = fields.Many2one('mail.activity',copy=False,readonly=True,ondelete='set null')
    escalation_activity_id = fields.Many2one('mail.activity',copy=False,readonly=True,ondelete='set null')
    early_key = fields.Char(copy=False,readonly=True)
    late_key = fields.Char(copy=False,readonly=True)
    escalation_key = fields.Char(copy=False,readonly=True)
    _uniq = models.Constraint('UNIQUE(pec_id,kind)','Esiste già una scadenza per questo tipo di richiesta nella stessa PEC.')
    _internal = frozenset(f'{slot}_{suffix}' for slot in ('early','late','escalation') for suffix in ('key','activity_id'))

    @api.depends('received','kind','extension_months','extension_notice','extension_basis','extension_reason','extra_holiday','claimed_due')
    def _compute_terms(self):
        for rec in self:
            original=extended=False
            state='none'
            if rec.received:
                if rec.kind=='tub':
                    original=tub_deadline(rec.received)
                elif rec.kind=='gdpr':
                    original=gdpr_deadline(rec.received,1,rec.extra_holiday)
                    if any((rec.extension_months,rec.extension_notice,rec.extension_basis,rec.extension_reason,rec.claimed_due)):
                        if rec.extension_notice and rec.extension_notice>original:
                            state='late'
                        elif (rec.extension_months and rec.extension_notice and rec.extension_notice>=rec.received
                              and rec.extension_basis and (rec.extension_reason or '').strip()):
                            cap=gdpr_deadline(rec.received,1+int(rec.extension_months),rec.extra_holiday)
                            if not rec.claimed_due or original<rec.claimed_due<=cap:
                                state,extended='valid',rec.claimed_due or cap
                            else:
                                state='incomplete'
                        else:
                            state='incomplete'
            elif rec.kind=='gdpr' and any((rec.extension_months,rec.extension_notice,rec.extension_basis,rec.extension_reason,rec.claimed_due)):
                state='incomplete'
            rec.original_due,rec.extended_due,rec.effective_due,rec.extension_state=original,extended,extended or original,state

    @api.depends('effective_due','fulfilment')
    def _compute_situation(self):
        for rec in self:
            rec.situation=rec._situation_on(today_it())

    def _situation_on(self, day):
        self.ensure_one()
        if self.fulfilment=='complete': return 'complete'
        if not self.effective_due: return 'verify'
        if day>self.effective_due: return 'overdue'
        return 'partial' if self.fulfilment=='partial' else 'waiting'

    @api.constrains('kind','reminder_early','reminder_late','fulfilment','completed_date')
    def _check_workflow(self):
        for rec in self:
            reminders=[x for x in (rec.reminder_early,rec.reminder_late) if x]
            if rec.fulfilment=='complete' and (not rec.completed_date or rec.completed_date>today_it() or (rec.received and rec.completed_date<rec.received)):
                raise ValidationError(_('Inserisci una data di completamento valida.'))
            if rec.kind=='tub' and (any(not 1<=x<90 for x in reminders) or reminders!=sorted(set(reminders))):
                raise ValidationError(_('Gli avvisi TUB devono essere crescenti, fra 1 e 89; usa 0 per disattivarne uno.'))
            if rec.fulfilment=='complete' and not rec.completed_date:
                raise ValidationError(_('Indica la data di completamento.'))
            if rec.completed_date and (rec.completed_date>today_it() or (rec.received and rec.completed_date<rec.received)):
                raise ValidationError(_('Data di completamento non coerente con la consegna o con la data odierna.'))

    @api.model_create_multi
    def create(self, vals_list):
        if any(self._internal & vals.keys() for vals in vals_list):
            raise ValidationError(_('I riferimenti alle attività sono gestiti automaticamente.'))
        recs=super(Richiesta,self.with_context(mail_create_nosubscribe=True,tracking_disable=True)).create(vals_list).with_env(self.env)
        recs._sync_activities(today_it())
        return recs

    def write(self, vals):
        if self._internal & vals.keys():
            raise ValidationError(_('I riferimenti alle attività sono gestiti automaticamente.'))
        result=super(Richiesta,self.with_context(tracking_disable=True,mail_create_nosubscribe=True)).write(vals)
        if {'pec_id','kind','fulfilment','reminder_early','reminder_late'} & vals.keys():
            self._sync_activities(today_it())
        return result

    def _sync_activities(self, day, forced_user=None):
        for rec in self.sorted('id'):
            self.env.cr.execute(SQL('SELECT id FROM %s WHERE id = %s FOR UPDATE',SQL.identifier(rec._table),rec.id))
            if not self.env.cr.fetchone():
                continue
            rec.invalidate_recordset(list(self._internal))
            enabled=rec.kind=='tub' and rec.received and rec.fulfilment!='complete'
            user=forced_user or rec.pratica_id.user_id or self.env.ref('base.user_admin')
            for slot, deadline, label in (
                ('early',rec.received+timedelta(days=rec.reminder_early) if enabled and rec.reminder_early else False,_('Primo promemoria — art. 119 TUB')),
                ('late',rec.received+timedelta(days=rec.reminder_late) if enabled and rec.reminder_late else False,_('Secondo promemoria — art. 119 TUB')),
                ('escalation',rec.effective_due+timedelta(days=1) if enabled and day>rec.effective_due else False,_('Valutare reclamo — art. 119 TUB')),
            ):
                field=f'{slot}_activity_id'
                key=f'{slot}_key'
                activity=rec[field]
                desired=fields.Date.to_string(deadline) if deadline else False
                if not deadline:
                    if activity: activity.unlink()
                    if rec[key]: super(Richiesta,rec).write({key:False})
                elif activity:
                    vals={}
                    if activity.date_deadline!=deadline: vals['date_deadline']=deadline
                    if activity.user_id!=user: vals['user_id']=user.id
                    if vals: activity.with_context(mail_activity_quick_update=True).write(vals)
                    if rec[key]!=desired: super(Richiesta,rec).write({key:desired})
                elif rec[key]!=desired:
                    act=rec.with_context(mail_activity_quick_update=True,mail_create_nosubscribe=True).activity_schedule('mail.mail_activity_data_todo',date_deadline=deadline,summary=label,user_id=user.id)
                    super(Richiesta,rec).write({field:act.id,key:desired})

    @api.model
    def _cron_refresh(self):
        day=today_it()
        domain=[('kind','=','tub'),('fulfilment','!=','complete'),('effective_due','<',day),('escalation_key','=',False)]
        batch=self.search(domain,limit=100)
        batch._sync_activities(day)
        self.env['ir.cron']._commit_progress(len(batch),remaining=self.search_count(domain))

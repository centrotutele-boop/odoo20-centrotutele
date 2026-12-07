import hashlib
import json
from datetime import timedelta
from html import escape
from email.utils import make_msgid

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import SQL
from odoo.tools.binary import BinaryBytes
from .transport_mime import File, prepare_message

CHANNELS=[('email','Email ordinaria'),('pec','PEC Aruba')]
SENDERS={'email':'centrotutele@gmail.com','pec':'centrotutele@pec.it'}
FASCICOLO={'ct_delega':'ct_delega_name','ct_identita':'ct_identita_name','ct_tessera':'ct_tessera_name'}
EDITABLE={'channel','recipient','subject','body','attachment_ids','signature'}
STATES=[('draft','Bozza'),('queued','Confermato · in coda'),('processing','Consegna in corso'),('sent','Accettato dal gestore'),('failed','Non inviato'),('uncertain','Esito incerto · non reinviare')]


class Pratica(models.Model):
    _inherit='ct.pratica'

    def action_ct_corrispondenza(self):
        self.ensure_one(); self.check_access('write')
        action=self.env['ir.actions.actions']._for_xml_id('ct_corrispondenza.action_messages')
        action.update(domain=[('pratica_id','=',self.id)],context={'default_pratica_id':self.id})
        return action


class Messaggio(models.Model):
    _name='ct.corrispondenza.messaggio'
    _description='Corrispondenza in uscita autorizzata dalla pratica'
    _rec_name='subject'
    _order='id desc'

    pratica_id=fields.Many2one('ct.pratica',string='Pratica',required=True,index=True,ondelete='restrict',readonly=True)
    channel=fields.Selection(CHANNELS,string='Canale',default='pec',required=True)
    sender=fields.Char('Mittente',compute='_compute_sender')
    recipient=fields.Char('Destinatario',required=True)
    subject=fields.Char('Oggetto',required=True)
    body=fields.Text('Testo',required=True)
    signature=fields.Text('Firma (facoltativa)',default='Centro Tutele')
    attachment_ids=fields.Many2many('ir.attachment',string='Allegati del fascicolo',copy=False)
    eligible_ids=fields.Many2many('ir.attachment',compute='_compute_eligible')
    state=fields.Selection(STATES,default='draft',required=True,readonly=True,copy=False,index=True)
    message_id=fields.Char('Message-ID',readonly=True,copy=False)
    provider_id=fields.Char('Identificativo gestore',readonly=True,copy=False)
    confirmed_by=fields.Many2one('res.users',string='Confermato da',readonly=True,copy=False)
    confirmed_on=fields.Datetime('Confermato il',readonly=True,copy=False)
    attempted_on=fields.Datetime('Ultimo tentativo',readonly=True,copy=False)
    wire=fields.Binary('Messaggio esatto (.eml)',attachment=True,readonly=True,copy=False)
    wire_name=fields.Char(readonly=True,copy=False)
    fingerprint=fields.Char(readonly=True,copy=False)
    wire_checksum=fields.Char(readonly=True,copy=False)
    attachment_summary=fields.Text('File inclusi nell’anteprima',readonly=True,copy=False)
    diagnosis=fields.Char('Esito tecnico',readonly=True,copy=False)

    @api.depends('channel')
    def _compute_sender(self):
        for rec in self: rec.sender=SENDERS.get(rec.channel)

    @api.depends('pratica_id')
    def _compute_eligible(self):
        for rec in self: rec.eligible_ids=rec._eligible()

    def _eligible(self):
        self.ensure_one()
        att=self.env['ir.attachment']
        if not self.pratica_id: return att
        self.pratica_id.check_access('read')
        return att.search([('res_model','=','ct.pratica'),('res_id','=',self.pratica_id.id),('public','=',False),('type','=','binary'),('res_field','in',[False,*FASCICOLO])])

    def _lock(self):
        self.ensure_one()
        self.env.cr.execute(SQL('SELECT id FROM %s WHERE id=%s FOR UPDATE',SQL.identifier(self._table),self.id))
        self.invalidate_recordset()

    @api.model_create_multi
    def create(self, vals_list):
        allowed=EDITABLE|{'pratica_id'}
        if any(set(v)-allowed for v in vals_list): raise UserError(_('Crea una nuova bozza dalla pratica.'))
        # Do not let RPC-provided default_* values prefill protected state or snapshots.
        ctx={k:v for k,v in self.env.context.items() if not k.startswith('default_') or k[8:] in allowed}
        records=super(Messaggio,self.with_context(ctx)).create(vals_list)
        for rec in records: rec.pratica_id.check_access('write')
        return records

    def write(self, vals):
        if not vals: return True
        if set(vals)-EDITABLE: raise UserError(_('Questi campi sono gestiti dalla procedura di invio.'))
        for rec in self.sorted('id'):
            rec.check_access('write'); rec._lock()
            if rec.state!='draft': raise UserError(_('Il messaggio confermato non è modificabile.'))
            super(Messaggio,rec).write(dict(vals,wire=False,wire_name=False,fingerprint=False,wire_checksum=False,attachment_summary=False))
        return True

    def _files(self):
        self.ensure_one()
        items=self.attachment_ids.sorted('id')
        items.check_access('read')
        if items-self._eligible(): raise UserError(_('Puoi inviare soltanto file privati appartenenti a questa pratica.'))
        if sum(items.mapped('file_size'))>15*1024*1024:
            raise UserError(_('Gli allegati superano complessivamente 15 MB.'))
        loaded=[]
        for a in items:
            filename=self.pratica_id[FASCICOLO[a.res_field]] if a.res_field in FASCICOLO else a.name
            data=bytes(a.raw)
            if not data: raise UserError(_('Uno degli allegati è vuoto o non leggibile.'))
            loaded.append((a.id,File(filename or a.name,a.mimetype or 'application/octet-stream',data)))
        return loaded

    def _fingerprint(self, loaded):
        self.ensure_one()
        metadata=[(id_,f.name,f.mime,hashlib.sha256(f.data).hexdigest()) for id_,f in loaded]
        payload=[self.pratica_id.id,self.pratica_id.partner_id.id,self.channel,self.sender,self.recipient,self.subject,self.body,self.signature or '',metadata]
        return hashlib.sha256(json.dumps(payload,ensure_ascii=False).encode()).hexdigest()

    def action_preview(self):
        self.ensure_one(); self.check_access('write'); self._lock(); self.pratica_id.check_access('write')
        if self.state!='draft': raise UserError(_('Apri una bozza per preparare l’anteprima.'))
        files=self._files()
        message_id=self.message_id or make_msgid(domain=self.sender.split('@')[1])
        try:
            raw=prepare_message(sender=self.sender,recipient=self.recipient.strip(),subject=self.subject,body='<div>'+escape(self.body).replace('\n','<br>')+'</div>',message_id=message_id,signature_text=self.signature or '',files=[f for _,f in files])
        except (ValueError,TypeError) as exc:
            raise UserError(_('Controlla indirizzo, oggetto, testo, segnaposto e nomi dei file.')) from exc
        super().write({'message_id':message_id,'wire':BinaryBytes(raw),'wire_name':'anteprima-corrispondenza.eml','fingerprint':self._fingerprint(files),'wire_checksum':hashlib.sha256(raw).hexdigest(),'attachment_summary':'\n'.join(f.name for _,f in files) or _('Nessun allegato')})
        return {'type':'ir.actions.act_window','res_model':self._name,'res_id':self.id,'views':[(self.env.ref('ct_corrispondenza.view_message_form').id,'form')],'target':'current','name':_('Corrispondenza della pratica')}

    def action_confirm(self):
        self.ensure_one(); self.check_access('write'); self._lock(); self.pratica_id.check_access('write')
        if self.state!='draft' or not self.wire or self.fingerprint!=self._fingerprint(self._files()):
            raise UserError(_('Riapri l’anteprima: il messaggio o gli allegati sono cambiati, oppure è già stato confermato.'))
        super().write({'state':'queued','confirmed_by':self.env.uid,'confirmed_on':fields.Datetime.now(),'diagnosis':False})

    def action_reset(self):
        self.ensure_one(); self.check_access('write'); self._lock()
        if self.state not in ('failed','queued'): raise UserError(_('Non riaprire un messaggio già trasmesso o dall’esito incerto.'))
        super().write({'state':'draft','wire':False,'wire_name':False,'attachment_summary':False,'fingerprint':False,'confirmed_by':False,'confirmed_on':False})

    def _claim(self):
        self.ensure_one(); self._lock()
        if self.state!='queued': return False
        super().write({'state':'processing','attempted_on':fields.Datetime.now()})
        return True

    def _deliver(self, send, transport):
        self.ensure_one()
        if self.state!='processing': return
        try:
            verified=self.with_user(self.confirmed_by).sudo(False)
            verified.pratica_id.check_access('write')
            if not self.wire or verified._fingerprint(verified._files())!=self.fingerprint:
                raise UserError(_('Anteprima non più valida.'))
            raw=bytes(self.wire)
            if hashlib.sha256(raw).hexdigest()!=self.wire_checksum:
                raise UserError(_('Il file dell’anteprima è cambiato.'))
        except (AccessError, UserError, ValueError):
            super().write({'state':'failed','diagnosis':_('Pratica o allegati non più accessibili oppure modificati. Nessun invio.')})
            return
        try:
            reference=send(self.channel,self.recipient.strip(),raw)
        except transport.BeforeDelivery:
            super().write({'state':'failed','diagnosis':_('Invio non accettato. Controlla configurazione o destinatario, poi riconferma la bozza.')})
        except Exception:
            super().write({'state':'uncertain','diagnosis':_('Impossibile confermare l’esito. Controlla la casella e le ricevute prima di qualsiasi nuovo invio.')})
        else:
            super().write({'state':'sent','provider_id':reference or False,'diagnosis':_('Accettato dal gestore. Per la consegna PEC verifica la ricevuta.')})

    @api.model
    def _cron_send(self):
        from . import transport_live as transport
        # A committed claim is never retried automatically: transport may accept a message before a crash.
        for stale in self.search([('state','=','processing'),('attempted_on','<',fields.Datetime.now()-timedelta(minutes=10))],limit=20):
            stale._lock()
            if stale.state=='processing': super(Messaggio,stale).write({'state':'uncertain','diagnosis':_('Tentativo interrotto. Verifica la casella prima di qualsiasi nuovo invio.')})
        row=self.search([('state','=','queued')],order='id',limit=1)
        if row and row._claim():
            cron=self.env['ir.cron']
            cron._commit_progress(remaining=1)
            row._deliver(transport.send,transport)
            cron._commit_progress(1,remaining=0)

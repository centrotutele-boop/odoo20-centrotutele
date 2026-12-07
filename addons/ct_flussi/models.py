from datetime import date, timedelta

from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.addons.ct_pratiche.models.pratica import CLOSED, STAGES
from odoo.addons.ct_prodotti.catalogo import PHASES

STAGE_PRODUCT = 'saldo_stralcio'
# Fasi di uscita negativa: si raggiungono sempre, senza controllo dei passi.
NEGATIVE = {'chiusa_negativa', 'annullata', 'Annullata', 'Chiusa negativa', 'Rigettata', 'Esito negativo', 'Rifiutata'}
PREAVVISO = 7
SCADENZA_HELP = 'Data di scadenza del prodotto'


def phase_list(service):
    return [k for k, _ in STAGES] if service == STAGE_PRODUCT else PHASES.get(service, [])


def phase_label(service, key):
    return dict(STAGES).get(key, key) if service == STAGE_PRODUCT else key


def phase_field(service):
    return 'stage' if service == STAGE_PRODUCT else 'ct_phase_' + service


def easter(year):
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    return date(year, month, (h + l - 7 * m + 114) % 31 + 1)


def festivo(d):
    fixed = {(1, 1), (1, 6), (4, 25), (5, 1), (6, 2), (8, 15), (11, 1), (12, 8), (12, 25), (12, 26)}
    return d.weekday() >= 5 or (d.month, d.day) in fixed or d == easter(d.year) + timedelta(days=1)


def termine_opposizione_di(notifica):
    """40 giorni dalla notifica (art. 641 c.p.c.), esclusi i giorni dal 1° al 31 agosto (sospensione feriale);
    se l'ultimo giorno è sabato, domenica o festivo nazionale, slitta al primo giorno lavorativo."""
    d, count = notifica, 0
    while count < 40:
        d += timedelta(days=1)
        if not (d.month == 8):
            count += 1
    while festivo(d):
        d += timedelta(days=1)
    return d


class FlussoPasso(models.Model):
    _name = 'ct.flusso.passo'
    _description = 'Modello di passo del flusso'
    _order = 'service, phase_index, sequence, id'

    service = fields.Selection(selection='_selection_service', string='Tipo di pratica', required=True, index=True)
    phase = fields.Char('Fase', required=True)
    phase_index = fields.Integer(compute='_compute_phase_index', store=True)
    phase_label = fields.Char('Fase ', compute='_compute_phase_label')
    sequence = fields.Integer(default=10)
    name = fields.Char('Passo', required=True)
    description = fields.Text('Istruzioni')
    required = fields.Boolean('Obbligatorio', default=True, help='Va segnato Fatto o Non applicabile prima di passare a una fase successiva.')
    days = fields.Integer('Promemoria dopo (giorni)', help='Crea un’attività in agenda questo numero di giorni dopo l’ingresso nella fase. 0 = nessuna.')
    active = fields.Boolean(default=True)

    @api.model
    def _selection_service(self):
        return self.env['ct.pratica'].fields_get(['service'], attributes=['selection'])['service']['selection']

    @api.depends('service', 'phase')
    def _compute_phase_index(self):
        for rec in self:
            phases = phase_list(rec.service)
            rec.phase_index = phases.index(rec.phase) if rec.phase in phases else 999

    @api.depends('service', 'phase')
    def _compute_phase_label(self):
        for rec in self:
            rec.phase_label = phase_label(rec.service, rec.phase)

    @api.constrains('service', 'phase')
    def _check_phase(self):
        for rec in self:
            if rec.phase not in phase_list(rec.service):
                raise ValidationError(_('La fase “%(phase)s” non esiste per questo tipo di pratica. Fasi valide: %(valid)s',
                                        phase=rec.phase, valid=', '.join(phase_label(rec.service, p) for p in phase_list(rec.service))))


class PraticaPasso(models.Model):
    _name = 'ct.pratica.passo'
    _description = 'Passo del flusso della pratica'
    _order = 'pratica_id, phase_index, sequence, id'

    pratica_id = fields.Many2one('ct.pratica', required=True, ondelete='cascade', index=True)
    template_id = fields.Many2one('ct.flusso.passo', ondelete='set null', index=True)
    service = fields.Selection(related='pratica_id.service')
    phase = fields.Char('Fase', required=True, readonly=True)
    phase_index = fields.Integer(readonly=True)
    phase_label = fields.Char('Fase ', compute='_compute_phase_label')
    sequence = fields.Integer(default=10)
    name = fields.Char('Passo', required=True, readonly=True)
    description = fields.Text('Istruzioni', readonly=True)
    required = fields.Boolean('Obbligatorio', readonly=True)
    days = fields.Integer(readonly=True)
    state = fields.Selection([('todo', 'Da fare'), ('done', 'Fatto'), ('na', 'Non applicabile')], string='Stato', default='todo', required=True)
    done_date = fields.Date('Data', readonly=True)
    done_user_id = fields.Many2one('res.users', string='Da', readonly=True)
    note = fields.Char('Nota')
    is_current = fields.Boolean(compute='_compute_is_current')
    activity_id = fields.Many2one('mail.activity', ondelete='set null', readonly=True)

    @api.depends('phase', 'service')
    def _compute_phase_label(self):
        for rec in self:
            rec.phase_label = phase_label(rec.service, rec.phase)

    @api.depends('phase', 'pratica_id.stage')
    def _compute_is_current(self):
        for rec in self:
            rec.is_current = rec.phase == rec.pratica_id._ct_phase()

    def write(self, vals):
        if 'state' not in vals:
            return super().write(vals)
        changed = self.filtered(lambda s: s.state != vals['state'])
        if vals['state'] in ('done', 'na'):
            vals = dict(vals, done_date=fields.Date.context_today(self), done_user_id=self.env.uid)
        else:
            vals = dict(vals, done_date=False, done_user_id=False)
        res = super().write(vals)
        labels = dict(self._fields['state'].selection)
        for step in changed:
            if step.activity_id and step.state != 'todo':
                step.activity_id.action_feedback(feedback=_('Passo segnato: %s', labels[step.state]))
            step.pratica_id.message_post(body=Markup('{}: <b>{}</b> → {}').format(step.phase_label, step.name, labels[step.state]),
                                         subtype_xmlid='mail.mt_note')
        return res

    def action_done(self):
        self.write({'state': 'done'})

    def action_na(self):
        self.write({'state': 'na'})

    def action_reset(self):
        self.write({'state': 'todo'})


class Promemoria(models.Model):
    _name = 'ct.pratica.promemoria'
    _description = 'Promemoria di una data di scadenza della pratica'

    pratica_id = fields.Many2one('ct.pratica', required=True, ondelete='cascade', index=True)
    field_name = fields.Char(required=True)
    activity_id = fields.Many2one('mail.activity', ondelete='set null')

    _uniq = models.Constraint('UNIQUE(pratica_id, field_name)', 'Un solo promemoria per data.')


class Pratica(models.Model):
    _inherit = 'ct.pratica'

    ct_passo_ids = fields.One2many('ct.pratica.passo', 'pratica_id', string='Flusso')
    ct_flusso_progress = fields.Float('Avanzamento flusso', compute='_compute_ct_flusso_progress', store=True, aggregator='avg')
    ct_flusso_aperti = fields.Integer('Passi obbligatori aperti nella fase', compute='_compute_ct_flusso_aperti')

    def _ct_phase(self):
        self.ensure_one()
        return self[phase_field(self.service)] if self.service == STAGE_PRODUCT or self.service in PHASES else False

    @api.depends('ct_passo_ids.state')
    def _compute_ct_flusso_progress(self):
        for rec in self:
            steps = rec.ct_passo_ids
            rec.ct_flusso_progress = 100.0 * len(steps.filtered(lambda s: s.state != 'todo')) / len(steps) if steps else 0.0

    @api.depends('ct_passo_ids.state', 'stage')
    def _compute_ct_flusso_aperti(self):
        for rec in self:
            current = rec._ct_phase()
            rec.ct_flusso_aperti = len(rec.ct_passo_ids.filtered(lambda s: s.phase == current and s.required and s.state == 'todo'))

    # ---------- generazione dei passi
    def _ct_genera_passi(self):
        templates = self.env['ct.flusso.passo'].sudo().search([('service', 'in', list(set(self.mapped('service'))))])
        by_service = {}
        for t in templates:
            by_service.setdefault(t.service, self.env['ct.flusso.passo'])
            by_service[t.service] |= t
        vals = []
        for rec in self:
            present = set(rec.ct_passo_ids.template_id.ids)
            for t in by_service.get(rec.service, []):
                if t.id not in present:
                    vals.append({'pratica_id': rec.id, 'template_id': t.id, 'phase': t.phase, 'phase_index': t.phase_index,
                                 'sequence': t.sequence, 'name': t.name, 'description': t.description, 'required': t.required, 'days': t.days})
        return self.env['ct.pratica.passo'].sudo().create(vals)

    def ct_segna_fasi_superate(self, note='Fase superata prima dei flussi: non verificato'):
        """Segna Non applicabile i passi ancora da fare delle fasi precedenti a quella attuale (pratiche importate o già avviate)."""
        for rec in self:
            phases = phase_list(rec.service)
            current = rec._ct_phase()
            if current not in phases:
                continue
            idx = phases.index(current)
            past = rec.ct_passo_ids.filtered(lambda s: s.phase_index < idx and s.state == 'todo')
            if past:
                past.sudo().with_context(tracking_disable=True).write({'state': 'na', 'note': note})
        return True

    def action_ct_aggiorna_passi(self):
        new = self._ct_genera_passi()
        self._ct_attiva_fase()
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'message': _('%s passi aggiunti dai modelli.', len(new)), 'type': 'info', 'sticky': False}}

    def _ct_attiva_fase(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if rec.stage in CLOSED:
                continue
            current = rec._ct_phase()
            for step in rec.ct_passo_ids.filtered(lambda s: s.phase == current and s.days > 0 and s.state == 'todo' and not s.activity_id):
                activity = rec.activity_schedule('mail.mail_activity_data_todo', date_deadline=today + timedelta(days=step.days),
                                                 summary=step.name[:200], note=step.description or '', user_id=rec.user_id.id)
                step.sudo().activity_id = activity

    # ---------- controllo del cambio di fase
    def _ct_check_avanzamento(self, vals):
        if self.env.context.get('ct_flusso_skip'):
            return
        for rec in self:
            fname = phase_field(rec.service)
            if fname not in vals:
                continue
            new, old = vals[fname], rec._ct_phase()
            phases = phase_list(rec.service)
            if new in NEGATIVE or new not in phases or old not in phases or phases.index(new) <= phases.index(old):
                continue
            limit = phases.index(new)
            missing = rec.ct_passo_ids.filtered(lambda s: s.required and s.state == 'todo' and s.phase_index < limit)
            if not missing:
                continue
            if self.env.su or self.env.user.has_group('ct_team.group_ct_responsabile') or self.env.user.has_group('base.group_system'):
                rec.message_post(body=Markup('{}<ul>{}</ul>').format(
                    _('Fase portata a “%s” con passi obbligatori ancora aperti:', phase_label(rec.service, new)),
                    Markup('').join(Markup('<li>{}: {}</li>').format(s.phase_label, s.name) for s in missing)), subtype_xmlid='mail.mt_note')
                continue
            if missing:
                lines = '\n'.join(f'• {s.phase_label}: {s.name}' for s in missing[:15])
                more = _('\n… e altri %s.', len(missing) - 15) if len(missing) > 15 else ''
                raise ValidationError(_('Per passare a “%(new)s” completa i passi obbligatori (Fatto o Non applicabile) nella scheda Flusso:\n%(lines)s%(more)s',
                                        new=phase_label(rec.service, new), lines=lines, more=more))

    # ---------- promemoria per le date di scadenza del prodotto
    @api.model
    def _ct_deadline_fields(self, service):
        prefix = f'ct_xav_{service}_'
        return [name for name, f in self._fields.items()
                if name.startswith(prefix) and f.type == 'date' and SCADENZA_HELP in (f.help or '')]

    def _ct_sync_promemoria(self):
        Prom = self.env['ct.pratica.promemoria'].sudo()
        today = fields.Date.context_today(self)
        for rec in self:
            names = self._ct_deadline_fields(rec.service)
            existing = {p.field_name: p for p in Prom.search([('pratica_id', '=', rec.id)])}
            for name in names:
                value = rec[name]
                prom = existing.get(name)
                if rec.stage in CLOSED or not value:
                    if prom:
                        prom.activity_id.unlink()
                        prom.unlink()
                    continue
                label = rec._fields[name].string
                due = max(today, value - timedelta(days=PREAVVISO))
                summary = _('Scadenza %(date)s: %(label)s', date=value.strftime('%d/%m/%Y'), label=label)
                if prom and prom.activity_id:
                    if prom.activity_id.date_deadline != due or prom.activity_id.summary != summary or prom.activity_id.user_id != rec.user_id:
                        prom.activity_id.write({'date_deadline': due, 'summary': summary, 'user_id': rec.user_id.id})
                else:
                    activity = rec.activity_schedule('mail.mail_activity_data_todo', date_deadline=due, summary=summary, user_id=rec.user_id.id)
                    if prom:
                        prom.activity_id = activity
                    else:
                        Prom.create({'pratica_id': rec.id, 'field_name': name, 'activity_id': activity.id})

    def _ct_termine_di(self):
        for rec in self.filtered(lambda r: r.service == 'opposizione_di'):
            notifica = rec.ct_xav_opposizione_di_data_notifica
            if notifica and not rec.ct_xav_opposizione_di_termine_opposizione:
                termine = termine_opposizione_di(notifica)
                super(Pratica, rec).write({'ct_xav_opposizione_di_termine_opposizione': termine})
                rec.message_post(body=_('Termine di opposizione calcolato: %(t)s (40 giorni dalla notifica del %(n)s, art. 641 c.p.c., '
                                        'con sospensione feriale di agosto e slittamento a sabato, domenica e festivi). Verificare sulla relata di notifica.',
                                        t=termine.strftime('%d/%m/%Y'), n=notifica.strftime('%d/%m/%Y')), subtype_xmlid='mail.mt_note')

    # ---------- ciclo di vita
    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._ct_genera_passi()
        records._ct_termine_di()
        records._ct_attiva_fase()
        records._ct_sync_promemoria()
        return records

    def write(self, vals):
        if any(k == 'stage' or k.startswith('ct_phase_') for k in vals):
            self._ct_check_avanzamento(vals)
            before = {rec.id: rec._ct_phase() for rec in self}
        else:
            before = None
        res = super().write(vals)
        if 'ct_xav_opposizione_di_data_notifica' in vals:
            self._ct_termine_di()
        if before is not None:
            moved = self.filtered(lambda r: r._ct_phase() != before.get(r.id))
            moved._ct_attiva_fase()
            for rec in moved.filtered(lambda r: r.stage in CLOSED):
                rec.ct_passo_ids.activity_id.filtered(lambda a: a.exists()).sudo().unlink()
        if before is not None or any(k.startswith('ct_xav_') or k == 'user_id' for k in vals):
            self._ct_sync_promemoria()
        return res

from datetime import timedelta
from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.exceptions import AccessError
from odoo.addons.ct_pratiche.models.pratica import CLOSED


class Quadro(models.Model):
    _name='ct.quadro'
    _description='Quadro pratiche Centro Tutele'

    name=fields.Char(required=True)
    all_count=fields.Integer(compute='_compute_summary')
    open_count=fields.Integer(compute='_compute_summary')
    overdue_count=fields.Integer(compute='_compute_summary')
    upcoming_count=fields.Integer(compute='_compute_summary')
    missing_creditor_count=fields.Integer(compute='_compute_summary')
    summary=fields.Html(compute='_compute_summary',sanitize=True)

    @api.model
    def _open_domain(self):
        return [('stage','not in',sorted(CLOSED))]

    @api.model
    def _activity_domain(self, period):
        today=fields.Date.context_today(self)
        domain=[('res_model','in',['ct.pratica','ct.richiesta.doc']),('active','=',True)]
        if period=='overdue': domain.append(('date_deadline','<',today))
        if period=='next': domain.extend([('date_deadline','>=',today),('date_deadline','<=',today+timedelta(days=7))])
        return domain

    def _compute_summary(self):
        case=self.env['ct.pratica']
        activity=self.env['mail.activity']
        groups=dict(case._read_group(self._open_domain(),['stage'],['__count']))
        info=case.fields_get(['stage'],attributes=['selection'])['stage']['selection']
        rows=Markup('').join(Markup('<li>{}: <strong>{}</strong></li>').format(label,groups.get(key,0)) for key,label in info if key not in CLOSED)
        vals=dict(all_count=case.search_count([]),open_count=sum(groups.values()),overdue_count=activity.search_count(self._activity_domain('overdue')),
                  upcoming_count=activity.search_count(self._activity_domain('next')),missing_creditor_count=case.search_count(self._open_domain()+[('creditor_id','=',False)]),summary=Markup('<ul>{}</ul>').format(rows))
        for rec in self:
            for k,v in vals.items(): rec[k]=v

    def _open_action(self, xmlid, domain=None, context=None):
        self.ensure_one()
        self.check_access('read')
        action=self.env['ir.actions.actions']._for_xml_id(f'ct_quadro.{xmlid}')
        self.env[action['res_model']].check_access('read')
        if domain is not None: action['domain']=domain
        if context is not None: action['context']=context
        return action

    def action_tutte(self):
        return self._open_action('action_posizioni',[])

    def action_fasi(self):
        return self._open_action('action_posizioni',self._open_domain(),{'group_by':'stage'})

    def action_creditori(self):
        return self._open_action('action_posizioni',self._open_domain(),{'group_by':'creditor_id'})

    def action_creditore_mancante(self):
        return self._open_action('action_posizioni',self._open_domain()+[('creditor_id','=',False)])

    def action_scadute(self):
        return self._open_action('action_agenda',self._activity_domain('overdue'))

    def action_prossime(self):
        return self._open_action('action_agenda',self._activity_domain('next'))


class Activity(models.Model):
    _inherit='mail.activity'

    ct_dashboard_case_id=fields.Many2one('ct.pratica',string='Pratica',compute='_compute_dashboard_case',groups='base.group_system')

    @api.depends('res_model','res_id')
    def _compute_dashboard_case(self):
        cases=self.filtered(lambda a:a.res_model=='ct.pratica')
        requests=self.filtered(lambda a:a.res_model=='ct.richiesta.doc')
        by_case={p.id:p for p in self.env['ct.pratica'].browse(cases.mapped('res_id')).exists()._filtered_access('read')}
        by_request={r.id:r.pratica_id for r in self.env['ct.richiesta.doc'].browse(requests.mapped('res_id')).exists()._filtered_access('read')}
        for act in self:
            act.ct_dashboard_case_id=(by_case if act.res_model=='ct.pratica' else by_request if act.res_model=='ct.richiesta.doc' else {}).get(act.res_id,False)

    def action_ct_dashboard_case(self):
        self.ensure_one()
        self.check_access('read')
        if not self.env.user.has_group('base.group_system'): raise AccessError(_('Accesso al quadro pratiche non consentito.'))
        case=self.ct_dashboard_case_id
        if not case: return False
        case.check_access('read')
        return {'type':'ir.actions.act_window','res_model':'ct.pratica','res_id':case.id,'views':[(self.env.ref('ct_pratiche.view_ct_pratica_form').id,'form')],'target':'current','name':_('Pratica')}

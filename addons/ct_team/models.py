from odoo import SUPERUSER_ID, _, api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.addons.ct_pratiche.models.pratica import CLOSED

PREFIX = {
    'saldo_stralcio': 'SAL', 'esdebitazione': 'ESD', 'opposizione_di': 'OPP', 'opposizione_pign': 'PIG',
    'cartelle': 'CAR', 'cqs_pp': 'CQS', 'revolving': 'REV', 'luce': 'LUC', 'gas': 'GAS',
    'tutela_legale': 'TUT', 'spazio_auto': 'SPA',
}
ESITI = [
    ('recuperato', 'Recuperato'), ('esdebitato', 'Esdebitato'), ('accordo', 'Accordo raggiunto'),
    ('rateizzazione', 'Rateizzazione attiva'), ('in_recupero', 'In corso di recupero'),
    ('contenzioso', 'Contenzioso'), ('prescrizione', 'Prescrizione'), ('archiviata', 'Archiviata'),
]
TEAM_GROUPS = 'base.group_system,ct_team.group_ct_operatore'
MANAGER_GROUPS = 'base.group_system,ct_team.group_ct_responsabile'


class Servizio(models.Model):
    _name = 'ct.servizio'
    _description = 'Prodotto Centro Tutele'
    _order = 'sequence, id'

    code = fields.Char('Codice', required=True)
    name = fields.Char('Prodotto', required=True)
    sequence = fields.Integer(default=10)
    team_ids = fields.Many2many('ct.team', 'ct_team_servizio_rel', 'servizio_id', 'team_id', string='Team')

    _code_uniq = models.Constraint('UNIQUE(code)', 'Esiste già un prodotto con questo codice.')


class Team(models.Model):
    _name = 'ct.team'
    _description = 'Team Centro Tutele'
    _order = 'name'

    name = fields.Char('Team', required=True)
    active = fields.Boolean(default=True)
    servizio_ids = fields.Many2many('ct.servizio', 'ct_team_servizio_rel', 'team_id', 'servizio_id', string='Prodotti seguiti')
    user_ids = fields.Many2many('res.users', 'ct_team_user_rel', 'team_id', 'user_id', string='Componenti',
                                domain=[('share', '=', False)])
    note = fields.Text('Note')

    @api.constrains('user_ids')
    def _check_members(self):
        for team in self:
            bad = team.user_ids.filtered(lambda u: not (u.has_group('ct_team.group_ct_operatore') or u.has_group('base.group_system')))
            if bad:
                raise ValidationError(_('Per entrare in un team l’utente deve essere almeno Operatore Centro Tutele: %s', ', '.join(bad.mapped('name'))))


class Users(models.Model):
    _inherit = 'res.users'

    ct_team_ids = fields.Many2many('ct.team', 'ct_team_user_rel', 'user_id', 'team_id', string='Team Centro Tutele')


class Partner(models.Model):
    _inherit = 'res.partner'

    ct_pratica_ids = fields.One2many(groups=TEAM_GROUPS)
    ct_pratica_count = fields.Integer(groups=TEAM_GROUPS)


class Pratica(models.Model):
    _inherit = 'ct.pratica'
    _rec_names_search = ['name', 'ct_code']

    user_id = fields.Many2one(domain=lambda self: [('all_group_ids', 'in', self._ct_assignable_groups().ids)])
    reply_activity_id = fields.Many2one(groups=TEAM_GROUPS)
    payment_activity_id = fields.Many2one(groups=TEAM_GROUPS)

    ct_code = fields.Char('N. pratica', copy=False, index=True, tracking=True)
    ct_esito = fields.Selection(ESITI, string='Esito', tracking=True)
    ct_date_open = fields.Date('Data apertura', default=fields.Date.context_today, tracking=True)
    ct_date_close = fields.Date('Data chiusura', compute='_compute_ct_date_close', store=True, readonly=False, tracking=True)
    ct_value = fields.Monetary('Valore pratica', tracking=True)
    ct_fee = fields.Monetary('Compenso pattuito', tracking=True)

    _ct_code_uniq = models.Constraint('UNIQUE(ct_code)', 'Il numero pratica deve essere unico.')

    @api.model
    def _ct_assignable_groups(self):
        return self.env.ref('base.group_system') | self.env.ref('ct_team.group_ct_operatore')

    @api.constrains('user_id')
    def _check_assignee_access(self):
        for rec in self:
            if rec.user_id.id != SUPERUSER_ID and not (rec.user_id.has_group('base.group_system') or rec.user_id.has_group('ct_team.group_ct_operatore')):
                raise ValidationError(_('L’assegnatario deve essere un operatore Centro Tutele.'))

    @api.depends('stage')
    def _compute_ct_date_close(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if rec.stage not in CLOSED:
                rec.ct_date_close = False
            elif not rec.ct_date_close:
                rec.ct_date_close = today

    @api.model
    def _ct_next_code(self, service):
        prefix = PREFIX.get(service)
        if not prefix:
            return False
        return self.env['ir.sequence'].sudo().next_by_code('ct.pratica.' + service)

    @api.model_create_multi
    def create(self, vals_list):
        default = self.default_get(['service']).get('service')
        for vals in vals_list:
            if not vals.get('ct_code'):
                vals['ct_code'] = self._ct_next_code(vals.get('service', default))
        return super().create(vals_list)

    @api.depends('ct_code', 'name')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f'{rec.ct_code} · {rec.name}' if rec.ct_code and rec.ct_code not in (rec.name or '') else rec.name


class Quadro(models.Model):
    _inherit = 'ct.quadro'

    ct_product_summary = fields.Html(groups=MANAGER_GROUPS)


class Activity(models.Model):
    _inherit = 'mail.activity'

    ct_dashboard_case_id = fields.Many2one(groups=MANAGER_GROUPS)
    ct_dashboard_partner_id = fields.Many2one(groups=MANAGER_GROUPS)
    ct_dashboard_service = fields.Char(groups=MANAGER_GROUPS)

    def action_ct_dashboard_case(self):
        self.ensure_one()
        self.check_access('read')
        if not (self.env.user.has_group('base.group_system') or self.env.user.has_group('ct_team.group_ct_responsabile')):
            raise AccessError(_('Accesso al quadro pratiche non consentito.'))
        case = self.ct_dashboard_case_id
        if not case:
            return False
        case.check_access('read')
        return {'type': 'ir.actions.act_window', 'res_model': 'ct.pratica', 'res_id': case.id,
                'views': [(self.env.ref('ct_pratiche.view_ct_pratica_form').id, 'form')], 'target': 'current', 'name': _('Pratica')}

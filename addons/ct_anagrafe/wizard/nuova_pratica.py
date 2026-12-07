from odoo import _, api, fields, models
from odoo.exceptions import UserError

# Prodotti per i quali ha senso indicare subito la controparte (creditore, ente, intermediario).
WITH_COUNTERPART = ('saldo_stralcio', 'opposizione_di', 'opposizione_pign', 'cqs_pp', 'revolving', 'cartelle')


class NuovaPratica(models.TransientModel):
    _name = 'ct.nuova.pratica'
    _description = 'Nuova pratica dall’anagrafica'

    partner_id = fields.Many2one('res.partner', string='Cliente', required=True, readonly=True)
    service = fields.Selection(selection='_selection_service', string='Tipo di pratica', required=True)
    creditor_id = fields.Many2one('res.partner', string='Controparte',
                                  domain="[('is_company', '=', True), ('id', '!=', partner_id)]",
                                  help='Creditore, ente o intermediario della pratica. Si può indicare anche dopo.')
    with_counterpart = fields.Boolean(compute='_compute_with_counterpart')
    user_id = fields.Many2one('res.users', string='Assegnatario', required=True, default=lambda self: self.env.user,
                              domain=lambda self: [('all_group_ids', 'in', self.env['ct.pratica']._ct_assignable_groups().ids)])
    title = fields.Char('Oggetto', help='Breve descrizione, es. il creditore o il numero del decreto. Facoltativo.')
    missing = fields.Char(related='partner_id.ct_missing', string='Dati mancanti nell’anagrafica')
    accept_missing = fields.Boolean('Apri comunque la pratica e completa l’anagrafica dopo')
    existing = fields.Char(compute='_compute_existing', string='Pratiche aperte dello stesso tipo')

    @api.model
    def _selection_service(self):
        return self.env['ct.pratica'].fields_get(['service'], attributes=['selection'])['service']['selection']

    @api.depends('service')
    def _compute_with_counterpart(self):
        for w in self:
            w.with_counterpart = w.service in WITH_COUNTERPART

    @api.depends('service', 'partner_id')
    def _compute_existing(self):
        for w in self:
            cases = self.env['ct.pratica'].search([('partner_id', '=', w.partner_id.id), ('service', '=', w.service),
                                                   ('stage', 'not in', ['chiusa_positiva', 'chiusa_negativa', 'annullata'])]) if w.service else []
            w.existing = ', '.join(c.display_name for c in cases)

    def action_create(self):
        self.ensure_one()
        if self.missing and not self.accept_missing:
            raise UserError(_('Nell’anagrafica mancano: %s. Completala oppure spunta “Apri comunque la pratica”.', self.missing))
        label = dict(self._selection_service())[self.service]
        subject = self.title or (self.creditor_id.name if self.creditor_id else self.partner_id.name)
        vals = {'name': f'{label} · {subject}', 'partner_id': self.partner_id.id, 'service': self.service, 'user_id': self.user_id.id}
        if self.creditor_id:
            vals['creditor_id'] = self.creditor_id.id
        case = self.env['ct.pratica'].create(vals)
        if self.missing:
            case.message_post(body=_('Pratica aperta con anagrafica incompleta. Mancano: %s', self.missing))
        return {'type': 'ir.actions.act_window', 'res_model': 'ct.pratica', 'res_id': case.id, 'view_mode': 'form',
                'views': [(False, 'form')], 'target': 'current'}

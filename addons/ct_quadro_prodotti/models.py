from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.addons.ct_pratiche.models.pratica import CLOSED, STAGES
from odoo.addons.ct_prodotti.catalogo import PHASES

# Prodotto che usa le fasi generali della pratica invece di un campo fase proprio.
STAGE_PRODUCT = 'saldo_stralcio'
CLOSED_DONE = ('chiusa_positiva', 'chiusa_negativa')


def phase_field(code):
    return 'stage' if code == STAGE_PRODUCT else 'ct_phase_' + code


def phase_options(code):
    return STAGES if code == STAGE_PRODUCT else [(p, p) for p in PHASES.get(code, [])]


class Quadro(models.Model):
    _inherit = 'ct.quadro'

    ct_product_summary = fields.Html('Avanzamento per prodotto', compute='_compute_ct_product_summary', sanitize=True)

    @api.model
    def _ct_products(self):
        return self.env['ct.pratica'].fields_get(['service'], attributes=['selection'])['service']['selection']

    def _compute_ct_product_summary(self):
        case = self.env['ct.pratica']
        by_status = {}
        for service, stage, count in case._read_group([], ['service', 'stage'], ['__count']):
            by_status.setdefault(service, {})[stage] = count
        rows = []
        for code, label in self._ct_products():
            status = by_status.get(code, {})
            total = sum(status.values())
            closed = sum(status.get(s, 0) for s in CLOSED_DONE)
            cancelled = status.get('annullata', 0)
            opened = total - closed - cancelled
            if total:
                fname = phase_field(code)
                counts = dict(case._read_group([('service', '=', code)], [fname], ['__count']))
                phases = Markup(', ').join(
                    Markup('{}: {}').format(plabel, counts[key])
                    for key, plabel in phase_options(code) if counts.get(key))
            else:
                phases = Markup('<span class="text-muted">{}</span>').format(_('Nessuna pratica'))
            link = Markup('<a href="/odoo/{}">{}</a>').format(self._ct_product_path(code), label)
            rows.append(Markup('<tr><td>{}</td><td class="text-end">{}</td><td class="text-end">{}</td><td class="text-end">{}</td><td class="text-end">{}</td><td>{}</td></tr>').format(
                link, total, opened, closed, cancelled, phases))
        head = Markup('<thead><tr><th>{}</th><th class="text-end">{}</th><th class="text-end">{}</th><th class="text-end">{}</th><th class="text-end">{}</th><th>{}</th></tr></thead>').format(
            _('Prodotto'), _('Totale'), _('Aperte'), _('Chiuse'), _('Annullate'), _('Pratiche per fase'))
        html = Markup('<table class="table table-sm table-hover">{}<tbody>{}</tbody></table>').format(head, Markup('').join(rows))
        for rec in self:
            rec.ct_product_summary = html

    @api.model
    def _ct_product_path(self, code):
        return 'ct-prodotto-' + code.replace('_', '-')

    def action_ct_prodotto(self):
        code = self.env.context.get('ct_service')
        if code not in dict(self._ct_products()):
            return False
        return self._open_ct_product(code)

    def _open_ct_product(self, code):
        self.ensure_one()
        self.check_access('read')
        action = self.env['ir.actions.actions']._for_xml_id('ct_quadro_prodotti.action_product_' + code)
        self.env['ct.pratica'].check_access('read')
        return action


class Pratica(models.Model):
    _inherit = 'ct.pratica'

    def _ct_refresh_quadro(self):
        self.env['ct.quadro'].invalidate_model(['ct_product_summary'])

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self._ct_refresh_quadro()
        return records

    def write(self, vals):
        result = super().write(vals)
        self._ct_refresh_quadro()
        return result

    def unlink(self):
        result = super().unlink()
        self._ct_refresh_quadro()
        return result


class Activity(models.Model):
    _inherit = 'mail.activity'

    ct_dashboard_partner_id = fields.Many2one(
        'res.partner', string='Cliente', compute='_compute_ct_dashboard_partner',
        search='_search_ct_dashboard_partner', groups='base.group_system')
    ct_dashboard_service = fields.Char(
        'Prodotto', compute='_compute_ct_dashboard_partner', groups='base.group_system')

    @api.depends('ct_dashboard_case_id')
    def _compute_ct_dashboard_partner(self):
        labels = dict(self.env['ct.pratica'].fields_get(['service'], attributes=['selection'])['service']['selection'])
        for act in self:
            case = act.ct_dashboard_case_id
            act.ct_dashboard_partner_id = case.partner_id
            act.ct_dashboard_service = labels.get(case.service) if case else False

    def _search_ct_dashboard_partner(self, operator, value):
        cases = self.env['ct.pratica'].search([('partner_id', operator, value)])
        requests = self.env['ct.richiesta.doc'].search([('pratica_id', 'in', cases.ids)])
        return ['|', '&', ('res_model', '=', 'ct.pratica'), ('res_id', 'in', cases.ids),
                '&', ('res_model', '=', 'ct.richiesta.doc'), ('res_id', 'in', requests.ids)]

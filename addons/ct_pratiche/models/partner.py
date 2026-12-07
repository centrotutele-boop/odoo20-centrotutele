from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    ct_pratica_ids = fields.One2many('ct.pratica', 'partner_id', groups='base.group_system')
    ct_pratica_count = fields.Integer(compute='_compute_ct_pratica_count', groups='base.group_system')

    @api.depends('ct_pratica_ids')
    def _compute_ct_pratica_count(self):
        totals = dict(self.env['ct.pratica']._read_group([('partner_id', 'in', self.ids)], ['partner_id'], ['__count']))
        for partner in self:
            partner.ct_pratica_count = totals.get(partner, 0)

    def action_ct_pratiche(self):
        self.ensure_one()
        self.check_access('read')
        self.env['ct.pratica'].check_access('read')
        action = self.env['ir.actions.actions']._for_xml_id('ct_pratiche.action_ct_pratiche')
        action.update(domain=[('partner_id', '=', self.id)], context={'default_partner_id': self.id})
        return action

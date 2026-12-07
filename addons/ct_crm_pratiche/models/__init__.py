from odoo import fields, models


class Pratica(models.Model):
    _inherit = 'ct.pratica'

    stage = fields.Selection(group_expand=True)

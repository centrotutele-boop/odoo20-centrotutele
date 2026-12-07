from odoo import fields, models


class Pratica(models.Model):
    _inherit = 'ct.pratica'

    ct_note_interne = fields.Text('Note interne', copy=False)
    ct_delega = fields.Binary('Delega', attachment=True, copy=False)
    ct_delega_name = fields.Char(copy=False)
    ct_identita = fields.Binary('Documento di identità', attachment=True, copy=False)
    ct_identita_name = fields.Char(copy=False)
    ct_tessera = fields.Binary('Tessera sanitaria', attachment=True, copy=False)
    ct_tessera_name = fields.Char(copy=False)

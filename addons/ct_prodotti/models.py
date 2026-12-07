from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from .catalogo import SERVICES, PHASES, definitions
from odoo.addons.ct_pratiche.models.pratica import STAGES

CLOSED_STATUS = {
    'Chiusa positiva': 'chiusa_positiva', 'Chiusa negativa': 'chiusa_negativa',
    'Annullata': 'annullata', 'Esdebitato': 'chiusa_positiva', 'Rigettata': 'chiusa_negativa',
    'Rimborso ottenuto': 'chiusa_positiva', 'Esito negativo': 'chiusa_negativa',
    'Rifiutata': 'chiusa_negativa', 'Attivata': 'chiusa_positiva', 'Chiusa': 'chiusa_positiva',
}

class Pratica(models.Model):
    _inherit = 'ct.pratica'

    service = fields.Selection(selection_add=SERVICES, ondelete={k: 'set default' for k,_ in SERVICES})
    locals().update(definitions())
    ct_display_phase = fields.Char('Fase', compute='_compute_ct_display_phase')

    @api.depends('stage', 'service', *('ct_phase_'+code for code in PHASES))
    def _compute_ct_display_phase(self):
        labels = dict(STAGES)
        for rec in self:
            rec.ct_display_phase = rec['ct_phase_'+rec.service] if rec.service in PHASES else labels.get(rec.stage)

    @api.model
    def _ct_sync_product_stage(self, vals, service, previous='Nuova'):
        vals = dict(vals)
        if service in PHASES:
            phase = vals.get('ct_phase_'+service, previous)
            if phase not in PHASES[service]:
                raise ValidationError(_('Seleziona una fase valida per il prodotto.'))
            vals['stage'] = 'nuova' if phase == 'Nuova' else CLOSED_STATUS.get(phase, 'raccolta')
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        default = self.default_get(['service']).get('service')
        return super().create([self._ct_sync_product_stage(v, v.get('service', default)) for v in vals_list])

    def write(self, vals):
        if 'service' in vals and any(rec.service != vals['service'] for rec in self):
            raise ValidationError(_('Il prodotto non si può cambiare dopo la creazione della pratica.'))
        if 'stage' not in vals and not any(k.startswith('ct_phase_') for k in vals):
            return super().write(vals)
        for rec in self:
            prev = rec['ct_phase_'+rec.service] if rec.service in PHASES else 'Nuova'
            super(Pratica, rec).write(rec._ct_sync_product_stage(vals, rec.service, prev))
        return True

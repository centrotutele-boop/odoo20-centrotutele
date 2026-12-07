from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.addons.ct_contatti.models.partner import CT_INTERNAL, clean_phone


CATEGORIES = [('banca','Banche'),('finanziaria','Finanziarie'),('spv','SPV'),('studio_legale','Studi legali'),('persona_fisica','Creditori persone fisiche'),('aziende','Creditori aziende')]
ROLES = [('dipendente','Dipendente interno'),('recuperatrice','Società di recupero esterna'),('professionista','Professionista esterno')]
EDITORS = 'base.group_partner_manager,base.group_system'


class ResPartner(models.Model):
    _inherit = 'res.partner'

    ct_creditor_type = fields.Selection(CATEGORIES,string='Categoria creditore',index=True,groups=CT_INTERNAL)
    ct_is_recovery = fields.Boolean('Società di recupero crediti',index=True,groups=CT_INTERNAL)
    ct_switchboard = fields.Char('Numero centralino',groups=CT_INTERNAL)
    ct_creditor_link_ids = fields.One2many('ct.creditor.link','owner_id',string='Referenti e incaricati',copy=False,groups=CT_INTERNAL)

    @api.onchange('ct_creditor_type','ct_is_recovery')
    def _onchange_ct_creditor_kind(self):
        if not self._origin.id:
            if self.ct_is_recovery or (self.ct_creditor_type and self.ct_creditor_type!='persona_fisica'):
                self.ct_contact_kind='azienda'
            elif self.ct_creditor_type=='persona_fisica':
                self.ct_contact_kind='persona'

    def _prepare_creditor_values(self, vals, rec=None):
        vals=dict(vals)
        if not rec and not {'is_company','ct_contact_kind'} & vals.keys():
            category=vals.get('ct_creditor_type',self.env.context.get('default_ct_creditor_type'))
            recovery=vals.get('ct_is_recovery',self.env.context.get('default_ct_is_recovery'))
            if category or recovery:
                vals['ct_contact_kind']='persona' if category=='persona_fisica' and not recovery else 'azienda'
        if 'ct_switchboard' in vals:
            if 'country_id' in vals:
                country=self.env['res.country'].browse(vals['country_id']).code
            else:
                country=rec.country_id.code if rec else self.env['res.country'].browse(self.env.context.get('default_country_id')).code
            vals['ct_switchboard']=clean_phone(vals['ct_switchboard'],country or 'IT',False)
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._prepare_creditor_values(vals) for vals in vals_list])

    def write(self, vals):
        if 'ct_switchboard' not in vals:
            return super().write(vals)
        for rec in self:
            super(ResPartner,rec).write(self._prepare_creditor_values(vals,rec))
        return True

    @api.constrains('ct_creditor_type','ct_is_recovery','ct_contact_kind','is_company','type','vat','parent_id')
    def _check_creditor_type(self):
        for partner in self.sudo():
            category=partner.ct_creditor_type
            if category and (partner.type!='contact' or partner.is_company != (category!='persona_fisica')):
                raise ValidationError(_('La categoria del creditore deve corrispondere al tipo di anagrafica: persona fisica oppure azienda.'))
            if partner.ct_is_recovery and (not partner.is_company or partner.type!='contact'):
                raise ValidationError(_('La società di recupero deve essere una scheda azienda.'))
        if self:
            self.env['ct.creditor.link'].sudo().search(['|',('owner_id','in',self.ids),('target_id','in',self.ids)])._check_ct_link()


class CreditorLink(models.Model):
    _name = 'ct.creditor.link'
    _description = 'Referente o incaricato del recupero'
    _rec_name = 'target_id'

    owner_id=fields.Many2one('res.partner',string='Creditore / società di recupero',required=True,index=True,ondelete='cascade')
    target_id=fields.Many2one('res.partner',string='Anagrafica collegata',required=True,index=True,ondelete='restrict')
    role=fields.Selection(ROLES,string='Rapporto',required=True,default='dipendente')
    notes=fields.Text('Note personali',groups=EDITORS)
    target_first_name=fields.Char(related='target_id.ct_first_name',string='Nome',compute_sudo=False)
    target_last_name=fields.Char(related='target_id.ct_last_name',string='Cognome',compute_sudo=False)
    target_phone=fields.Char(related='target_id.phone',string='Telefono',compute_sudo=False)
    target_mobile=fields.Char(related='target_id.ct_mobile',string='Cellulare',compute_sudo=False)
    target_switchboard=fields.Char(related='target_id.ct_switchboard',string='Centralino',compute_sudo=False)
    target_email=fields.Char(related='target_id.email',string='Email',compute_sudo=False)
    target_pec=fields.Char(related='target_id.ct_pec',string='PEC',compute_sudo=False)
    _uniq = models.Constraint('UNIQUE(owner_id,target_id,role)','Questa anagrafica è già collegata con lo stesso rapporto.')

    @api.constrains('owner_id','target_id','role','notes')
    def _check_ct_link(self):
        for link in self:
            owner,target=link.owner_id,link.target_id
            owner.check_access('write')
            target.check_access('read')
            if owner==target or owner.type!='contact' or target.type!='contact':
                raise ValidationError(_('Collega due anagrafiche distinte, non indirizzi secondari.'))
            if not (owner.ct_creditor_type or owner.ct_is_recovery):
                raise ValidationError(_('Il titolare del collegamento deve essere un creditore o una società di recupero.'))
            if link.role=='recuperatrice' and (not owner.ct_creditor_type or not target.is_company or not target.ct_is_recovery):
                raise ValidationError(_('Una delega esterna collega un creditore a un’azienda classificata come società di recupero.'))
            if link.role!='recuperatrice' and target.is_company:
                raise ValidationError(_('Dipendente e professionista devono essere persone fisiche.'))
            if link.role=='professionista' and not owner.ct_is_recovery:
                raise ValidationError(_('Il professionista esterno va collegato alla società di recupero.'))

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


def related(path, label):
    return fields.Char(string=label, related=path, readonly=True, compute_sudo=False)


class Pratica(models.Model):
    _inherit = 'ct.pratica'

    ct_saldo_title = fields.Char('Titolo', compute='_compute_saldo_title')
    ct_debtor_phone = related('partner_id.phone', 'Telefono')
    ct_debtor_mobile = related('partner_id.ct_mobile', 'Cellulare')
    ct_debtor_email = related('partner_id.email', 'Email')
    ct_debtor_cf = related('partner_id.ct_fiscal_code', 'Codice fiscale')
    ct_employer_id = fields.Many2one(related='partner_id.ct_employer_id', string='Datore di lavoro', compute_sudo=False)
    ct_salary_month = fields.Monetary('Stipendio mensile', currency_field='currency_id', copy=False)
    ct_recovery_company_id = fields.Many2one('res.partner', string='Società di recupero', ondelete='restrict', copy=False)
    ct_recovery_person_id = fields.Many2one('res.partner', string='Addetto al recupero / avvocato', ondelete='restrict', copy=False)
    ct_recovery_companies = fields.Many2many('res.partner', compute='_compute_recovery_choices')
    ct_recovery_people = fields.Many2many('res.partner', compute='_compute_recovery_choices')
    ct_company_phone = related('ct_recovery_company_id.phone', 'Telefono')
    ct_company_mobile = related('ct_recovery_company_id.ct_mobile', 'Cellulare')
    ct_company_email = related('ct_recovery_company_id.email', 'Email')
    ct_company_pec = related('ct_recovery_company_id.ct_pec', 'PEC')
    ct_recovery_person_phone = related('ct_recovery_person_id.phone', 'Telefono')
    ct_recovery_person_mobile = related('ct_recovery_person_id.ct_mobile', 'Cellulare')
    ct_recovery_person_email = related('ct_recovery_person_id.email', 'Email')
    ct_recovery_person_pec = related('ct_recovery_person_id.ct_pec', 'PEC')
    ct_contract_ids = fields.One2many('ct.saldo.contratto','pratica_id',string='Contratti e crediti',copy=False)
    ct_fee_percent = fields.Float('Compenso (%)',digits=(6,2),copy=False)
    ct_fee_amount = fields.Monetary('Compenso stimato', compute='_compute_fee',currency_field='currency_id')

    @api.depends('service','name','creditor_id.name','partner_id.name')
    def _compute_saldo_title(self):
        for rec in self:
            rec.ct_saldo_title = (f"{rec.creditor_id.name or _('Creditore da indicare')} — {rec.partner_id.name or _('Debitore da indicare')}" if rec.service == 'saldo_stralcio' else rec.name)

    @api.depends('creditor_id.ct_creditor_link_ids.role','creditor_id.ct_creditor_link_ids.target_id.active','ct_recovery_company_id.ct_creditor_link_ids.role','ct_recovery_company_id.ct_creditor_link_ids.target_id.active')
    def _compute_recovery_choices(self):
        for rec in self:
            links = rec.creditor_id.ct_creditor_link_ids
            rec.ct_recovery_companies = links.filtered(lambda l: l.role=='recuperatrice' and l.target_id.active).target_id
            people = links.filtered(lambda l: l.role=='dipendente' and l.target_id.active).target_id
            if rec.ct_recovery_company_id in rec.ct_recovery_companies:
                people |= rec.ct_recovery_company_id.ct_creditor_link_ids.filtered(lambda l: l.role in ('dipendente','professionista') and l.target_id.active).target_id
            rec.ct_recovery_people = people

    @api.onchange('creditor_id')
    def _onchange_recovery_creditor(self):
        self.ct_recovery_company_id = False
        self.ct_recovery_person_id = False

    @api.onchange('ct_recovery_company_id')
    def _onchange_recovery_company(self):
        if self.ct_recovery_person_id not in self.ct_recovery_people:
            self.ct_recovery_person_id = False

    @api.constrains('creditor_id','ct_recovery_company_id','ct_recovery_person_id')
    def _check_recovery_choices(self):
        for rec in self:
            if rec.ct_recovery_company_id and rec.ct_recovery_company_id not in rec.ct_recovery_companies:
                raise ValidationError(_('La società non è collegata al titolare del credito come mandataria.'))
            if rec.ct_recovery_person_id and rec.ct_recovery_person_id not in rec.ct_recovery_people:
                raise ValidationError(_('Il referente non è collegato al titolare o alla società di recupero selezionata.'))

    @api.depends('debt_amount','agreed_amount','ct_fee_percent','currency_id')
    def _compute_fee(self):
        for rec in self:
            amount = max(rec.debt_amount-rec.agreed_amount,0)*rec.ct_fee_percent/100 if rec.agreed_amount > 0 else 0
            rec.ct_fee_amount = rec.currency_id.round(amount) if rec.currency_id else amount

    @api.constrains('ct_fee_percent','ct_salary_month','currency_id','service')
    def _check_saldo_amounts(self):
        eur=self.env.ref('base.EUR')
        for rec in self.filtered(lambda x:x.service=='saldo_stralcio'):
            if not 0 <= rec.ct_fee_percent <= 100 or rec.ct_salary_month < 0:
                raise ValidationError(_('Indica una percentuale da 0 a 100 e uno stipendio non negativo.'))
            if rec.currency_id != eur:
                raise ValidationError(_('Gli importi del Saldo e Stralcio devono essere in euro.'))

    @api.model_create_multi
    def create(self, vals_list):
        fallback=self.default_get(['service']).get('service')
        eur_id=self.env.ref('base.EUR').id
        prepared=[]
        for vals in vals_list:
            vals=dict(vals)
            if vals.get('service',fallback)=='saldo_stralcio':
                vals.setdefault('currency_id',eur_id)
                if not vals.get('name'):
                    p=self.env['res.partner']
                    vals['name']=f"{p.browse(vals.get('creditor_id')).name or _('Creditore da indicare')} — {p.browse(vals.get('partner_id')).name or _('Debitore da indicare')}"
            prepared.append(vals)
        records=super().create(prepared)
        for rec in records.filtered('ct_contract_ids'): rec._sync_contract_total()
        return records

    def write(self, vals):
        result=super().write(vals)
        if 'debt_amount' in vals or 'ct_contract_ids' in vals:
            for rec in self.filtered('ct_contract_ids'): rec._sync_contract_total()
        return result

    def _sync_contract_total(self):
        for rec in self:
            if rec.service=='saldo_stralcio':
                total=rec.currency_id.round(sum(rec.ct_contract_ids.mapped('amount')))
                if rec.currency_id.compare_amounts(rec.debt_amount,total):
                    super(Pratica, rec.with_context(tracking_disable=True)).write({'debt_amount':total})


class SaldoContratto(models.Model):
    _name='ct.saldo.contratto'
    _description='Contratto nella pratica Saldo e Stralcio'
    _rec_name='contract_number'
    _check_company_auto=False

    pratica_id=fields.Many2one('ct.pratica',required=True,index=True,ondelete='cascade')
    currency_id=fields.Many2one(related='pratica_id.currency_id',compute_sudo=False)
    ndg=fields.Char('NDG')
    contract_number=fields.Char('Numero contratto')
    amount=fields.Monetary('Importo del credito',required=True,currency_field='currency_id')

    @api.constrains('pratica_id','amount')
    def _check_amount(self):
        for line in self:
            if line.pratica_id.service!='saldo_stralcio' or line.amount<0:
                raise ValidationError(_('Inserisci un debito non negativo su una pratica Saldo e Stralcio.'))

    @api.model_create_multi
    def create(self, vals_list):
        records=super().create(vals_list)
        records.pratica_id._sync_contract_total()
        return records

    def write(self, vals):
        previous=self.pratica_id
        result=super().write(vals)
        (previous | self.pratica_id)._sync_contract_total()
        return result

    def unlink(self):
        parent=self.pratica_id
        result=super().unlink()
        parent._sync_contract_total()
        return result

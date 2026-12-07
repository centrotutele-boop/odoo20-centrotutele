from datetime import date, timedelta
from odoo import Command, fields
from odoo.tests import Form, new_test_user
from odoo.tools.binary import BinaryBytes
from odoo.exceptions import UserError
from lxml import etree

assert env.cr.dbname.startswith('ct_test_')
assert not env['ir.mail_server'].search_count([('active','=',True)])
assert env['ir.module.module'].search_count([('name','=','ct_operativo'),('state','=','installed')])==1
u=new_test_user(env, login='qa_saldo_local', groups='ct_team.group_ct_operatore,base.group_partner_manager')
env.ref('ct_team.team_saldo').user_ids=[Command.link(u.id)]
P=env['res.partner'].with_user(u).with_context(tracking_disable=True,mail_create_nosubscribe=True)
company=P.create({'name':'QA Datore Srl','ct_contact_kind':'azienda'})
creditor=P.create({'name':'QA Banca','ct_contact_kind':'azienda','ct_creditor_type':'banca'})
agency=P.create({'name':'QA Mandataria','ct_contact_kind':'azienda','ct_is_recovery':True,'email':'mandataria@example.test','ct_pec':'mandataria@pec.example.test'})
agent=P.create({'name':'QA Legale','email':'legale@example.test'})
links=env['ct.creditor.link']
links.create({'owner_id':creditor.id,'target_id':agency.id,'role':'recuperatrice'})
links.create({'owner_id':agency.id,'target_id':agent.id,'role':'professionista'})
f=Form(P,view='ct_anagrafica_guidata.view_new_contact')
f.ct_contact_kind='persona'
f.ct_first_name='maria'
f.ct_last_name='rossi'
f.ct_fiscal_code='RSSMRA80A41H501Y'
f.street='Via di Collaudo 1'
f.zip='16121'
f.city='Genova'
f.email='maria@example.test'
f.ct_mobile='333 123 4567'
f.ct_employer_id=company
p=f.save()
assert p.ct_first_name=='Maria' and p.ct_last_name=='Rossi' and p.ct_birth_date==date(1980,1,1) and p.ct_mobile=='+393331234567'
a=p.action_ct_nuova_pratica()
w=Form(env['ct.nuova.pratica'].with_user(u).with_context(a['context']))
w.service='saldo_stralcio'; w.creditor_id=creditor
wizard=w.save()
assert 'privacy' in wizard.missing.lower(), wizard.missing
try:
    wizard.action_create()
except UserError:
    pass
else:
    raise AssertionError('Conferma mancante non bloccata')
wizard.accept_missing=True
rec=env['ct.pratica'].with_user(u).browse(wizard.action_create()['res_id'])
assert rec.partner_id==p and rec.user_id==u and rec.creditor_id==creditor
print('OK: anagrafica guidata, normalizzazione, apposito avviso privacy e pratica dal wizard',flush=True)
pay=fields.Date.today()+timedelta(days=30); reply=fields.Date.today()+timedelta(days=10)
rec.with_context(mail_activity_quick_update=True).write({'ct_salary_month':1700,'ct_recovery_company_id':agency.id,'ct_recovery_person_id':agent.id,'ct_contract_ids':[Command.create({'ndg':'QA-01','contract_number':'A','amount':4200}),Command.create({'ndg':'QA-02','contract_number':'B','amount':3800})],'offered_amount':2800,'agreed_amount':3200,'ct_fee_percent':10,'payment_mode':'rateale','installment_count':4,'proposal_date':fields.Date.today(),'reply_deadline':reply,'payment_deadline':pay, 'ct_note_interne':'Solo collaudo; nessuna trasmissione.'})
for field in ('ct_delega','ct_identita','ct_tessera'):
    rec[field]=BinaryBytes(b'Documento fittizio di collaudo')
    rec[field+'_name']=field+'-test.txt'
    assert rec[field]
rec.message_post(body='Nota interna sintetica',subtype_xmlid='mail.mt_note')
env.flush_all(); env.invalidate_all()
assert rec.currency_id.name=='EUR' and rec.debt_amount==8000 and rec.ct_fee_amount==480
assert rec.ct_saldo_title == f'{creditor.name} \u2014 {p.name}' and rec.ct_employer_id == company, (rec.ct_saldo_title, p.name, rec.ct_employer_id.id, company.id)
assert rec.ct_debtor_email==p.email and rec.ct_debtor_cf==p.ct_fiscal_code
assert rec.ct_company_email==agency.email and rec.ct_recovery_person_email==agent.email
assert rec.ct_salary_month==1700 and rec.offered_amount==2800 and rec.agreed_amount==3200 and rec.installment_count==4
assert rec.activity_ids.mapped('date_deadline') and {pay,reply}.issubset(set(rec.activity_ids.mapped('date_deadline')))
assert 'Nota interna sintetica' in ' '.join(rec.message_ids.mapped('body'))
arch=etree.fromstring(rec.get_view(env.ref('ct_pratiche.view_ct_pratica_form').id,'form')['arch'].encode())
for field in ('ct_saldo_title','ct_salary_month','ct_contract_ids','ct_fee_amount','payment_deadline','ct_recovery_person_id','ct_delega','ct_identita','ct_tessera'):
    assert arch.xpath(f'//field[@name="{field}"]'),field
assert arch.xpath('//chatter')
assert not env['mail.mail'].search_count([('state','=','outgoing')])
print('VERIFICATO:',rec.ct_code,'fase',rec.ct_display_phase,'contratti',len(rec.ct_contract_ids),'debito',rec.debt_amount,'compenso',rec.ct_fee_amount,'allegati',3,'scadenze',len(rec.activity_ids),'email in coda',0,flush=True)

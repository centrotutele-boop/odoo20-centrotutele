from ast import literal_eval
from lxml import etree
from odoo.tests import TransactionCase, tagged, new_test_user
from odoo.exceptions import AccessError

@tagged('post_install','-at_install','ct_quadro_prodotti_qa')
class TestQuadroProdotti(TransactionCase):
    def test_prodotti_e_fasi_effettive(self):
        q=self.env.ref('ct_quadro.quadro')
        self.assertIn('ct_product_summary',q._fields)
        client=self.env['res.partner'].create({'name':'QA Cliente'})
        model=self.env['ct.pratica']
        model.create([{'name':'QA Luce in analisi','partner_id':client.id,'service':'luce','ct_phase_luce':'Analisi bolletta'}, {'name':'QA Luce chiusa','partner_id':client.id,'service':'luce','ct_phase_luce':'Attivata'}, {'name':'QA Saldo annullata','partner_id':client.id,'service':'saldo_stralcio','stage':'annullata'}])
        html=etree.HTML(q.ct_product_summary)
        self.assertEqual(len(html.xpath('//tbody/tr')),11)
        row=html.xpath("//tr[td/a[normalize-space(.)='Luce']]")[0]
        self.assertEqual([x.xpath('normalize-space(.)') for x in row.xpath('td')[1:5]],['2','1','1','0'])
        self.assertIn('Analisi bolletta: 1',row.xpath('normalize-space(.)'))
        self.assertIn('Attivata: 1',row.xpath('normalize-space(.)'))
        self.assertIn('Nessuna pratica',html.xpath("//tr[td/a[normalize-space(.)='Gas']]")[0].xpath('normalize-space(.)'))
        model.search([('service','=','luce'),('stage','=','raccolta')]).ct_phase_luce='Offerta proposta'
        self.assertIn('Offerta proposta: 1',q.ct_product_summary)

    def test_azioni_usano_pratiche_originali_e_gruppi_del_prodotto(self):
        q=self.env.ref('ct_quadro.quadro')
        self.assertIn('ct_product_summary',q._fields)
        for code in ('saldo_stralcio','luce','esdebitazione','cartelle'):
            act=self.env.ref('ct_quadro_prodotti.action_product_'+code)
            self.assertEqual(act.res_model,'ct.pratica')
            self.assertEqual(literal_eval(act.domain),[('service','=',code)])
            self.assertEqual(literal_eval(act.context)['group_by'],'stage' if code=='saldo_stralcio' else 'ct_phase_'+code)
        visitor=new_test_user(self.env,login='qa_quadro_prodotti',groups='base.group_user')
        with self.assertRaises(AccessError): q.with_user(visitor).read(['ct_product_summary'])

from datetime import timedelta
from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'ct_quadro_prodotti_qa')
class TestAgendaFiltri(TransactionCase):
    def test_filtro_cliente_e_assegnatario(self):
        a, b = self.env['res.partner'].create([{'name': 'QA Cliente Alfa'}, {'name': 'QA Cliente Beta'}])
        pa = self.env['ct.pratica'].create({'name': 'QA alfa', 'partner_id': a.id, 'service': 'luce'})
        pb = self.env['ct.pratica'].create({'name': 'QA beta', 'partner_id': b.id})
        pec = self.env['ct.richiesta.pec'].create({'name': 'QA PEC', 'pratica_id': pa.id})
        req = self.env['ct.richiesta.doc'].create({'pec_id': pec.id, 'kind': 'gdpr'})
        day = fields.Date.context_today(pa) + timedelta(days=1)
        for rec in (pa, pb, req):
            rec.with_context(mail_activity_quick_update=True).activity_schedule(
                'mail.mail_activity_data_todo', date_deadline=day, user_id=pa.user_id.id)
        acts = self.env['mail.activity'].search([('ct_dashboard_partner_id', 'ilike', 'Alfa')])
        self.assertEqual(acts, pa.activity_ids | req.activity_ids)
        self.assertEqual(pa.activity_ids.ct_dashboard_partner_id, a)
        self.assertEqual(pa.activity_ids.ct_dashboard_service, 'Luce')
        mine = self.env['mail.activity'].search([('user_id', '=', pa.user_id.id), ('ct_dashboard_partner_id', '=', b.id)])
        self.assertEqual(mine, pb.activity_ids)
        agenda = self.env.ref('ct_quadro.action_agenda')
        self.assertEqual(agenda.search_view_id, self.env.ref('ct_quadro_prodotti.view_agenda_search'))

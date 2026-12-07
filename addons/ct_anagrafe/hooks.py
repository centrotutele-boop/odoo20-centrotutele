def post_init_hook(env):
    """Chi ha già almeno una pratica diventa cliente Centro Tutele."""
    partners = env['ct.pratica'].with_context(active_test=False).search([]).partner_id
    partners.sudo().write({'ct_is_client': True})

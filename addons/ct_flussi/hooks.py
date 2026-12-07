def post_init_hook(env):
    """Crea i passi sulle pratiche esistenti. I passi delle fasi già superate vengono segnati “Non applicabile”
    con una nota: non risulta verificato che siano stati fatti prima dell’introduzione dei flussi."""
    cases = env['ct.pratica'].with_context(active_test=False).search([])
    cases._ct_genera_passi()
    cases.ct_segna_fasi_superate()
    cases._ct_sync_promemoria()

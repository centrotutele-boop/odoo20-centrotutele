{
    'name': 'Anagrafe clienti Centro Tutele',
    'version': '20.0.1.0.1',
    'summary': 'Scheda cliente completa, pratiche del cliente e Nuova pratica dall’anagrafica',
    'license': 'LGPL-3',
    'category': 'Services',
    'depends': ['ct_team', 'ct_anagrafica_guidata'],
    'data': [
        'security/ir.access.csv',
        'wizard/nuova_pratica_views.xml',
        'views/partner_views.xml',
        'views/menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
}

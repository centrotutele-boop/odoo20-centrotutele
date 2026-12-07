{
    'name': 'Team e visibilità Centro Tutele',
    'version': '20.0.1.0.0',
    'summary': 'Operatori e responsabili, team per prodotto, numero pratica, esito, valore e compenso',
    'license': 'LGPL-3',
    'category': 'Services',
    'depends': ['ct_quadro_prodotti', 'ct_saldo_dettaglio', 'ct_corrispondenza', 'ct_navigazione'],
    'data': [
        'security/groups.xml',
        'security/ir.access.csv',
        'data/servizi.xml',
        'data/sequences.xml',
        'views/team_views.xml',
        'views/pratica_views.xml',
        'views/menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
}

{
    'name': 'Flussi di lavoro Centro Tutele',
    'version': '20.0.1.0.0',
    'summary': 'Passi per tipo di pratica, controllo del cambio di fase, promemoria delle scadenze, termine opposizione a decreto ingiuntivo',
    'license': 'LGPL-3',
    'category': 'Services',
    'depends': ['ct_team'],
    'data': [
        'security/ir.access.csv',
        'data/flussi.xml',
        'views/flussi_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
}

{
    'name': 'Operatività Centro Tutele',
    'version': '20.0.1.0.0',
    'summary': 'Dal contatto (WhatsApp, Instagram, PEC, sportello) alla pratica in un clic, ingresso XML-RPC per Hermes, screening clausole abusive (linea CGUE C-667/24) sulle opposizioni',
    'license': 'LGPL-3',
    'category': 'Services',
    'depends': ['ct_anagrafe', 'ct_flussi', 'ct_crm_pratiche'],
    'external_dependencies': {'python': ['phonenumbers']},
    'data': [
        'security/groups.xml',
        'data/flussi_amco.xml',
        'views/lead_views.xml',
        'views/pratica_views.xml',
    ],
    'installable': True,
}

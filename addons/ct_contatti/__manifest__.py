{
    'name': 'Centro Tutele — Anagrafica contatti',
    'version': '20.0.1.0.0',
    'category': 'Services',
    'license': 'LGPL-3',
    'depends': ['contacts', 'phone_validation'],
    'external_dependencies': {'python': ['phonenumbers', 'stdnum']},
    'data': ['security/ir.access.csv','views/partner.xml'],
    'installable': True,
}

import re
from datetime import date

from .models import PREFIX

# Ultimo numero usato in XAdv per prefisso nel 2026 (backup del 23/11/2026): i nuovi numeri ripartono da qui.
XADV_LAST = {2026: {'SAL': 10, 'ESD': 3, 'CAR': 1, 'TUT': 3, 'SPA': 2, 'OPP': 1}}
CODE_RE = re.compile(r'XADV ([A-Z]{3})-(\d{4})-(\d{4})')


def post_init_hook(env):
    cases = env['ct.pratica'].with_context(active_test=False, tracking_disable=True).search([], order='id')
    last = {year: dict(v) for year, v in XADV_LAST.items()}
    seen = {}
    pending = env['ct.pratica']
    for case in cases:
        m = CODE_RE.search(case.name or '')
        if not m:
            pending |= case
            continue
        base = f'{m[1]}-{m[2]}-{m[3]}'
        seen[base] = seen.get(base, 0) + 1
        code = base if seen[base] == 1 else f'{base}/{seen[base]}'
        case.ct_code = code
        year = int(m[2])
        last.setdefault(year, {})
        last[year][m[1]] = max(last[year].get(m[1], 0), int(m[3]))
    Range = env['ir.sequence.date_range'].sudo()
    for service, prefix in PREFIX.items():
        seq = env.ref('ct_team.seq_' + service)
        for year, numbers in last.items():
            if prefix not in numbers:
                continue
            start, end = date(year, 1, 1), date(year, 12, 31)
            rng = Range.search([('sequence_id', '=', seq.id), ('date_from', '=', start)], limit=1)
            if not rng:
                rng = Range.create({'sequence_id': seq.id, 'date_from': start, 'date_to': end})
            rng.number_next_actual = max(rng.number_next_actual, numbers[prefix] + 1)
    for case in pending:
        case.ct_code = case._ct_next_code(case.service)
    for case in cases.filtered(lambda c: c.stage in ('chiusa_positiva', 'chiusa_negativa', 'annullata') and not c.ct_date_close):
        case.ct_date_close = case.write_date.date()
    # le pratiche esistenti hanno ricevuto la data di oggi come valore predefinito: si usa la data di creazione
    for case in cases:
        case.ct_date_open = case.create_date.date()

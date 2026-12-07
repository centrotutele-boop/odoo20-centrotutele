"""Calcolo del codice fiscale da cognome, nome, sesso, data e luogo di nascita (D.M. 23/12/1976).
Il risultato va verificato sul documento: in caso di omocodia l'Agenzia delle Entrate assegna un codice diverso."""
import unicodedata
from functools import lru_cache

from stdnum.it import codicefiscale as cf
from odoo.addons.ct_contatti.models.partner import places

MESI = 'ABCDEHLMPRST'
VOCALI = set('AEIOU')


def _lettere(value):
    value = unicodedata.normalize('NFKD', value or '').encode('ascii', 'ignore').decode().upper()
    return ''.join(c for c in value if 'A' <= c <= 'Z')


def _parti(value):
    s = _lettere(value)
    return [c for c in s if c not in VOCALI], [c for c in s if c in VOCALI]


def codice_cognome(cognome):
    cons, voc = _parti(cognome)
    return (''.join(cons + voc) + 'XXX')[:3]


def codice_nome(nome):
    cons, voc = _parti(nome)
    if len(cons) >= 4:
        return cons[0] + cons[2] + cons[3]
    return (''.join(cons + voc) + 'XXX')[:3]


def _norm(value):
    return ' '.join(_lettere_spazi(value).split())


def _lettere_spazi(value):
    value = unicodedata.normalize('NFKD', value or '').encode('ascii', 'ignore').decode().upper()
    return ''.join(c if 'A' <= c <= 'Z' else ' ' for c in value)


@lru_cache(maxsize=1)
def _indice_luoghi():
    index = {}
    for code, (name, prov, status) in places().items():
        index.setdefault(_norm(name), []).append((code, prov or '', status))
    return index


def codice_luogo(luogo, provincia=None):
    """Restituisce (codice catastale, messaggio). Il codice è None se il luogo non si trova o è ambiguo."""
    hits = _indice_luoghi().get(_norm(luogo), [])
    if provincia:
        hits = [h for h in hits if h[1] == provincia.upper()] or hits
    attuali = [h for h in hits if h[2] != 'soppresso'] or hits
    codes = sorted({h[0] for h in attuali})
    if not codes:
        return None, 'Luogo di nascita non trovato nell’archivio dei comuni e degli Stati esteri.'
    if len(codes) > 1:
        return None, 'Più comuni con questo nome: indica la provincia di nascita.'
    return codes[0], None


def calcola(cognome, nome, sesso, data, luogo, provincia=None):
    """Restituisce (codice fiscale, messaggio). Il codice è None se mancano dati o il luogo non è univoco."""
    if not (cognome and nome and sesso in ('M', 'F') and data and luogo):
        return None, None
    belfiore, msg = codice_luogo(luogo, provincia)
    if not belfiore:
        return None, msg
    day = data.day + (40 if sesso == 'F' else 0)
    base = f'{codice_cognome(cognome)}{codice_nome(nome)}{data.year % 100:02d}{MESI[data.month - 1]}{day:02d}{belfiore}'
    return base + cf.calc_check_digit(base), None


def sesso_da_codice(code):
    if code and len(code) == 16:
        try:
            return 'F' if int(code[9:11].translate(str.maketrans('LMNPQRSTUV', '0123456789'))) > 40 else 'M'
        except ValueError:
            return False
    return False

"""
Contractor lookup (docs/CARD-contractor-lookup.md): contractor names from extracted bank
statement rows, one row per name, written as a tagger lookup. Plain functions, no Streamlit,
no Claude call.

Rows used: money out only, Zelle lines and check rows whose payee came from the register
(status 'payee filled'). Everything else (card, transfer, ACH...) is left out.
"""
import re
from difflib import SequenceMatcher

TAG = 'Independent Contractor'
SOURCE = 'contractor_extract'
LOOKUP_COLS = ['vendor_name', 'tag', 'subcategory', 'source', 'date_tagged']
DUP_COL = 'Possible duplicate of'

# words that belong to the payment rail, not the payee
_RAIL_WORDS = {'ZELLE', 'PAYMENT', 'TO', 'FROM', 'REF', 'CONF', 'CONFIRMATION', 'ID', 'SENT'}
_ZELLE = re.compile(r'\bzelle\b', re.I)
_TO = re.compile(r'\bto\b', re.I)

# same near-name check as tagger_page._similar_history
_SIMILAR_CUTOFF = 0.8
_MIN_SIMILAR_NAME = 5


def zelle_name(description):
    """The payee in a Zelle line: words after TO with no digits, rail words dropped."""
    m = _TO.search(description)
    rest = description[m.end():] if m else description
    words = [w for w in rest.split()
             if not re.search(r'\d', w) and re.sub(r'[^A-Za-z]', '', w).upper() not in _RAIL_WORDS]
    return ' '.join(words)


def name_key(name):
    """Uppercased, punctuation removed, single spaces."""
    return ' '.join(re.sub(r'[^A-Z0-9 ]', ' ', str(name).upper()).split())


def _payee(t):
    """(name, rail) for a contractor payment, else None."""
    if t['amount'] >= 0:
        return None
    if t.get('status') == 'payee filled':
        return t['description'].strip(), 'check'
    if _ZELLE.search(t['description']):
        return zelle_name(t['description']), 'Zelle'
    return None


def _similar(a, b):
    """Best SequenceMatcher ratio of the shorter name against same-length word runs of the longer."""
    aw, bw = name_key(a).lower().split(), name_key(b).lower().split()
    if len(aw) > len(bw):
        aw, bw = bw, aw
    if not aw or len(''.join(aw)) < _MIN_SIMILAR_NAME:
        return 0.0
    name, k = ' '.join(aw), len(aw)
    return max(SequenceMatcher(None, name, ' '.join(bw[i:i + k])).ratio()
               for i in range(max(1, len(bw) - k + 1)))


def build_contractor_table(txns):
    """One row per name key (first-seen spelling): vendor_name, payments, total, rails, DUP_COL.
    txns are bank statement rows after fill_checks. Near-duplicates are flagged, never merged."""
    rows = {}
    for t in txns:
        hit = _payee(t)
        if not hit or not hit[0]:
            continue
        name, rail = hit
        r = rows.setdefault(name_key(name), {'vendor_name': name, 'payments': 0, 'total': 0.0, 'rails': set()})
        r['payments'] += 1
        r['total'] += abs(t['amount'])
        r['rails'].add(rail)
    table = list(rows.values())
    for r in table:
        r['total'] = round(r['total'], 2)
        r['rails'] = ', '.join(x for x in ('Zelle', 'check') if x in r['rails'])
        r[DUP_COL] = ', '.join(o['vendor_name'] for o in table
                               if o is not r and _similar(r['vendor_name'], o['vendor_name']) >= _SIMILAR_CUTOFF)
    return table


def lookup_rows(table_rows, today):
    """The tagger lookup ({client_id}_lookup.csv columns) from the reviewed table rows.
    Rows the preparer renamed to the same name become one entry; blank names are skipped."""
    out, seen = [], set()
    for r in table_rows:
        name = str(r.get('vendor_name') or '').strip()
        if not name or name_key(name) in seen:
            continue
        seen.add(name_key(name))
        out.append({'vendor_name': name, 'tag': TAG, 'subcategory': f'Contract Labor – {name}',
                    'source': SOURCE, 'date_tagged': today})
    return out

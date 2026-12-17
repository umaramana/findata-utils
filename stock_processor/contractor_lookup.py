"""
Contractor lookup (docs/CARD-contractor-lookup.md): contractor names from extracted bank
statement rows, one row per name, written as a tagger lookup. Plain functions, no Streamlit,
no Claude call.

Rows used: money out only, Zelle lines and check rows whose payee came from the register
(status 'payee filled'). Everything else (card, transfer, ACH...) is left out.
"""
import csv
import os
import re

from name_match import SIMILAR_CUTOFF, similar_score

LOOKUPS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lookups')
TAG = 'Independent Contractor'
SOURCE = 'contractor_extract'
LOOKUP_COLS = ['vendor_name', 'tag', 'subcategory', 'source', 'date_tagged']
DUP_COL = 'Possible duplicate of'

# words that belong to the payment rail, not the payee
_RAIL_WORDS = {'ZELLE', 'PAYMENT', 'TO', 'FROM', 'REF', 'CONF', 'CONFIRMATION', 'ID', 'SENT'}
_ZELLE = re.compile(r'\bzelle\b', re.I)
_TO = re.compile(r'\bto\b', re.I)
_FOR = re.compile(r'\bfor\b', re.I)


def zelle_name(description):
    """The payee in a Zelle line: words after TO and before any FOR memo, with no digits,
    rail words dropped."""
    m = _TO.search(description)
    rest = description[m.end():] if m else description
    rest = _FOR.split(rest, 1)[0]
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
    """The tagger's near-name score (name_match), tried both ways round so the flag is symmetric."""
    return max(similar_score(a, b), similar_score(b, a))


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
                               if o is not r and _similar(r['vendor_name'], o['vendor_name']) >= SIMILAR_CUTOFF)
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


def lookup_csv(rows):
    """The lookup rows as CSV bytes for download (LOOKUP_COLS header). Nothing is written to disk."""
    import io
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=LOOKUP_COLS, extrasaction='ignore', lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode('utf-8')

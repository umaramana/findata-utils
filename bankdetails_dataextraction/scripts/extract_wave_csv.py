"""
Wave bank-transactions CSV (docs/CARD-wave-csv-lookup.md).

Columns DATE, DESCRIPTION, DEBIT ..., CREDIT ..., BALANCE ... (matched by first word). Report-title
lines above the header are skipped. Which of DEBIT / CREDIT is money in is read from the BALANCE
column. Returns the Regions shape so bank_statements, fill_checks and the Contractor lookup work unchanged.
"""
import csv
import re
from datetime import datetime

_DATE_FORMATS = ('%Y-%m-%d', '%m/%d/%Y', '%m/%d/%y', '%b %d, %Y', '%B %d, %Y')
_CHECK_RE = re.compile(r'^check\s*#?\s*(\d+)$', re.I)


def _amount(cell):
    s = (cell or '').strip().replace('$', '').replace(',', '')
    if not s:
        return None
    neg = s.startswith('(') and s.endswith(')')
    try:
        v = float(s.strip('()'))
    except ValueError:
        return None
    return -v if neg else v


def _date(cell):
    for f in _DATE_FORMATS:
        try:
            return datetime.strptime(cell.strip(), f).date()
        except ValueError:
            pass
    return None


def _table(text):
    """(column index by first word, data rows) from the first row with DATE and DESCRIPTION."""
    rows = list(csv.reader(text.lstrip('﻿').splitlines()))
    for i, r in enumerate(rows):
        words = [c.strip().split(' ')[0].upper() if c.strip() else '' for c in r]
        if 'DATE' in words and 'DESCRIPTION' in words:
            return {w: j for j, w in enumerate(words) if w}, rows[i + 1:]
    raise ValueError('Wave CSV: no header row with DATE and DESCRIPTION columns found')


def _debit_is_money_in(items):
    """Vote from rows where the balance moved: does it go up by debit - credit, or by credit - debit?"""
    votes_in = votes_out = 0
    prev = None
    for _, debit, credit, bal in items:
        if bal is None:
            continue
        if prev is not None and (debit or credit):
            delta, net = bal - prev, (debit or 0.0) - (credit or 0.0)
            if abs(delta - net) < 0.005:
                votes_in += 1
            elif abs(delta + net) < 0.005:
                votes_out += 1
        prev = bal
    if votes_in == votes_out:
        raise ValueError('Wave CSV: the BALANCE column does not show whether DEBIT is money in or out')
    return votes_in > votes_out


def parse_statement(pages):
    """pages: [csv text]. Returns {period, transactions, printed_totals (none in a Wave CSV), unparsed}."""
    cols, rows = _table('\n'.join(pages))

    def cell(r, name):
        j = cols.get(name)
        return r[j] if j is not None and j < len(r) else ''

    items = [(r, _amount(cell(r, 'DEBIT')), _amount(cell(r, 'CREDIT')), _amount(cell(r, 'BALANCE')))
             for r in rows if any(c.strip() for c in r)]
    debit_in = _debit_is_money_in(items)

    txns, unparsed = [], []
    for r, debit, credit, _ in items:
        if debit is None and credit is None:
            continue
        net = (debit or 0.0) - (credit or 0.0)
        amount = round(net if debit_in else -net, 2)
        desc = re.sub(r'\s+', ' ', cell(r, 'DESCRIPTION').strip())
        d = _date(cell(r, 'DATE'))
        if d is None:
            unparsed.append(','.join(r))
            continue
        cm = _CHECK_RE.match(desc)
        if cm:
            desc = f'Check #{cm.group(1)}'
        section = ('Deposits & Credits' if amount >= 0 else 'Checks' if cm else 'Withdrawals')
        txns.append({'date': d, 'description': desc, 'amount': amount, 'section': section})

    dates = [t['date'] for t in txns]
    return {'period': (min(dates), max(dates)) if dates else None, 'transactions': txns,
            'printed_totals': {}, 'unparsed': unparsed}


def reconcile(result):
    """A Wave CSV has no printed totals: {section: (None, extracted, None)}."""
    out = {}
    for t in result['transactions']:
        out[t['section']] = out.get(t['section'], 0.0) + abs(t['amount'])
    return {k: (None, round(v, 2), None) for k, v in out.items()}

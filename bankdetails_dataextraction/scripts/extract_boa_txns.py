"""
Bank of America business checking statements (docs/CARD-boa-statement.md).

The text layer puts each part of a row on its own line: the date (01/05/26), 1-3 description
lines, then the amount alone (-1,000.00). Totals work the same way: the label line, then the
amount line. The checks table is read across two columns as date / check no. / amount triples.
Returns the Regions shape so bank_statements, fill_checks and the Contractor lookup work unchanged.
"""
import re
from datetime import date

_MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
           'september', 'october', 'november', 'december']
_PERIOD_RE = re.compile(r'\b([A-Z][a-z]+) (\d{1,2}), (\d{4}) to ([A-Z][a-z]+) (\d{1,2}), (\d{4})\b')
_DATE_RE = re.compile(r'^(\d\d)/(\d\d)/(\d\d)$')
_AMT_RE = re.compile(r'^-?\$?-?([\d,]+\.\d\d)$')
_CHECK_NO_RE = re.compile(r'^(\d+)\*?$')
_PAGE_RE = re.compile(r'^Page \d+ of \d+$|\s!\s+Account #')

# heading -> (sign, section); sign 0 = a block with no rows
_SECTIONS = {
    'deposits and other credits': (1, 'Deposits & Credits'),
    'withdrawals and other debits': (-1, 'Withdrawals'),
    'checks': (-1, 'Checks'),
    'service fees': (-1, 'Fees'),
    'daily ledger balances': (0, None),
}
_TOTALS = {'total ' + k: v[1] for k, v in _SECTIONS.items() if v[1]}
_COLUMN_TITLES = {'date', 'description', 'amount', 'check #', 'balance ($)', 'balance($)'}


def parse_period(text):
    """(start_date, end_date) from 'for January 1, 2026 to January 31, 2026', or None."""
    for m in _PERIOD_RE.finditer(text):
        sm, sd, sy, em, ed, ey = m.groups()
        if sm.lower() in _MONTHS and em.lower() in _MONTHS:
            return (date(int(sy), _MONTHS.index(sm.lower()) + 1, int(sd)),
                    date(int(ey), _MONTHS.index(em.lower()) + 1, int(ed)))
    return None


def _norm(line):
    line = re.sub(r'\s*-\s*continued$', '', line.strip(), flags=re.I)
    return re.sub(r'\s+', ' ', line).lower()


def _amount(line):
    m = _AMT_RE.match(line)
    return float(m.group(1).replace(',', '')) if m else None


def parse_statement(pages):
    """
    pages: list of page texts. Returns dict:
      period          (start, end) dates
      transactions    [{date, description, amount, section}]  (checks: description 'Check #637')
      printed_totals  {section: positive amount} from the 'Total ...' lines
      summary         {'beginning', 'ending', section: positive} from the page 1 Account summary
      unparsed        rows that started with a date but never got an amount
    """
    period = None
    for text in pages:
        period = parse_period(text)
        if period:
            break
    if period is None:
        raise ValueError('statement period line not found ("for ... to ...")')

    txns, totals, summary, unparsed = [], {}, {}, []
    sign, section = 0, None
    row = None             # open row: {'date', 'desc': [...], 'no'}
    want = None            # what the next amount line is: ('total', sec) / ('skip',) / ('summary', key) / ('line',)
    in_summary = False

    def close_open_row():
        nonlocal row
        if row:
            unparsed.append(' '.join([row['date'].strftime('%m/%d/%y')] + row['desc']))
        row = None

    for text in pages:
        for raw in text.split('\n'):
            line = re.sub(r'\s+', ' ', raw.strip())
            if not line or _PAGE_RE.search(line):
                continue
            key = _norm(line)
            amt = _amount(line)

            if in_summary:
                if amt is not None and want:
                    summary[want[1]] = amt
                    if want[1] == 'ending':
                        in_summary = False
                    want = None
                elif key.startswith('beginning balance'):
                    want = ('summary', 'beginning')
                elif key.startswith('ending balance'):
                    want = ('summary', 'ending')
                elif key in _SECTIONS and _SECTIONS[key][1]:
                    want = ('summary', _SECTIONS[key][1])
                continue
            if key == 'account summary':
                in_summary = True
                continue

            if want == ('line',):          # the count after 'Total # of checks'
                want = None
                continue
            if want and amt is not None:
                if want[0] == 'total':
                    totals[want[1]] = totals.get(want[1], 0.0) + amt
                want = None
                continue
            if key in _TOTALS:
                close_open_row()
                want = ('total', _TOTALS[key])
                continue
            if key.startswith('subtotal for') or key == 'total # of checks':
                close_open_row()
                want = ('skip',) if key.startswith('subtotal') else ('line',)
                continue
            if key in _SECTIONS:
                close_open_row()
                sign, section = _SECTIONS[key]
                continue
            if key == 'continued on the next page':
                close_open_row()
                sign, section = 0, None
                continue
            if not sign or key in _COLUMN_TITLES:
                continue

            dm = _DATE_RE.match(line)
            if dm:
                close_open_row()
                mm, dd, yy = dm.groups()
                row = {'date': date(2000 + int(yy), int(mm), int(dd)), 'desc': [], 'no': None}
                continue
            if row is None:
                continue
            if amt is not None and (section != 'Checks' or row['no']):
                desc = f"Check #{row['no']}" if section == 'Checks' else ' '.join(row['desc'])
                txns.append({'date': row['date'], 'description': desc,
                             'amount': sign * amt, 'section': section})
                row = None
                continue
            cm = _CHECK_NO_RE.match(line)
            if section == 'Checks' and cm and not row['no']:
                row['no'] = cm.group(1)
            else:
                row['desc'].append(line)
    close_open_row()

    return {'period': period, 'transactions': txns, 'printed_totals': totals,
            'summary': summary, 'unparsed': unparsed}


def reconcile(result):
    """{section: (printed, extracted, ok)}, printed from the 'Total ...' line or else the Account summary.
    With a summary, 'Ending balance' checks beginning + every extracted row = printed ending."""
    extracted = {}
    for t in result['transactions']:
        extracted[t['section']] = extracted.get(t['section'], 0.0) + abs(t['amount'])
    summary = result.get('summary', {})
    out = {}
    for name in [v[1] for v in _SECTIONS.values() if v[1]]:
        ex = round(extracted.get(name, 0.0), 2)
        pr = result['printed_totals'].get(name, summary.get(name))
        if pr is None:
            if ex:
                out[name] = (None, ex, None)
        else:
            out[name] = (round(pr, 2), ex, abs(pr - ex) < 0.005)
    if 'beginning' in summary and 'ending' in summary:
        calc = round(summary['beginning'] + sum(t['amount'] for t in result['transactions']), 2)
        out['Ending balance'] = (round(summary['ending'], 2), calc, abs(calc - summary['ending']) < 0.005)
    return out

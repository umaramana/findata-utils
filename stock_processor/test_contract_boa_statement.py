#!/usr/bin/env python3
"""
The BoA checking Contract (features/boa_statement/*.feature) run with pytest-bdd.

Steps build made-up page texts in the BoA layout (docs/CARD-boa-statement.md) and drive the real
code: bank_statements.parse_file with format 'Bank of America checking', apply_register,
contractor_lookup. All names are invented (ACME, KLMN).

Usage (Windows python, from stock_processor):
  python -m pytest test_contract_boa_statement.py
"""
from datetime import date

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

import bank_statements as B
import contractor_lookup as cl

scenarios('features/boa_statement')

HEADER = 'ACME ROOFING CO   !   Account # #### #### ####   !   January 1, 2026 to January 31, 2026'
PERIOD = 'for January 1, 2026 to January 31, 2026'


def q(name):
    return r'"(?P<{}>[^"]*)"'.format(name)


def _page(*lines):
    return '\n'.join([HEADER, 'Page 3 of 12'] + list(lines))


def _rows(ctx, section):
    return [t for t in ctx['res']['transactions'] if t['section'] == section]


@pytest.fixture
def ctx():
    return {'fmt': None, 'pages': [], 'register': None}


@given(parsers.re('the statement format ' + q('fmt')))
def _(ctx, fmt):
    ctx['fmt'] = fmt


@given(parsers.re('a page with ' + q('line')))
def _(ctx, line):
    ctx['pages'] = [_page(line)]


@given(parsers.re('the ' + q('header') + ' section lines'))
def _(ctx, header, docstring):
    ctx['pages'] = [_page(PERIOD), _page(header, *docstring.split('\n'))]


@given(parsers.re(r'a BoA statement with check (?P<no>\d+) for (?P<amt>-[\d,.]+)'))
def _(ctx, no, amt):
    ctx['pages'] = [_page(PERIOD), _page('Checks', 'Date', 'Check #', 'Amount', '01/02/26', no, amt,
                                         'Total checks', '-$' + amt[1:])]


@given(parsers.re(r'the check register has (?P<no>\d+) paid to ' + q('payee') + r' for (?P<amt>[\d.]+)'))
def _(ctx, no, payee, amt):
    ctx['register'] = {no: (payee, float(amt))}


MARKETING = ['Pay ACME bills online with KLMN Mobile Banking.',
             '$500+ in new card purchases on a business debit card each month',
             'Visit acmebank.example/business for details 1.888.555.0100',
             'Rewards may vary. Fees may apply.',
             'Earned cash back 30 days after the statement period']


@given('a withdrawals page that ends with "continued on the next page" followed by 5 lines of marketing '
       'text with a "$500+" in them')
def _(ctx):
    ctx['pages'] = [_page(PERIOD),
                    _page('Withdrawals and other debits', 'Date', 'Description', 'Amount',
                          '01/30/26', 'Zelle payment to ACME Roofing LLC Conf# A1BCDE3F', '-250.00',
                          'continued on the next page', *MARKETING),
                    _page('Withdrawals and other debits - continued', 'Date', 'Description', 'Amount',
                          'Total withdrawals and other debits', '-$250.00',
                          'Service fees', *MARKETING)]


@given('the page 1 summary "Beginning balance" $52,757.27, credits 57,321.92, debits -27,580.63, '
       'checks -27,333.00, fees -0.00, "Ending balance" $55,165.56')
def _(ctx):
    ctx['pages'] = [_page(PERIOD, 'Account summary',
                          'Beginning balance on January 1, 2026', '$52,757.27',
                          'Deposits and other credits', '57,321.92',
                          'Withdrawals and other debits', '-27,580.63',
                          'Checks', '-27,333.00',
                          'Service fees', '-0.00',
                          'Ending balance on January 31, 2026', '$55,165.56',
                          '# of deposits/credits: 1', '# of withdrawals/debits: 1')]


@given('the extracted rows add up to those section totals')
def _(ctx):
    ctx['pages'].append(_page(
        'Deposits and other credits', 'Date', 'Description', 'Amount',
        '01/05/26', 'ACME BANK MOBILE 01/05 ########## DEPOSIT *MOBILE', '57,321.92',
        'Total deposits and other credits', '$57,321.92',
        'Withdrawals and other debits', 'Date', 'Description', 'Amount',
        '01/06/26', 'KLMN PAYROLL DES:ACH PMT ID:X3788', 'CCD', '-27,580.63',
        'Total withdrawals and other debits', '-$27,580.63',
        'Checks', 'Date', 'Check #', 'Amount', '01/02/26', '637', '-27,333.00',
        'Total checks', '-$27,333.00', 'Total # of checks', '1'))


@given('the legal notice page, "Daily ledger balances", the check-image list and a '
       '"This page intentionally left blank" page')
def _(ctx):
    ctx['pages'] = [
        _page(PERIOD),
        _page('IMPORTANT INFORMATION:', 'BANK DEPOSIT ACCOUNTS',
              'Deposit agreement - fees may apply to deposits and withdrawals 30 days after 12/31/25.',
              'Electronic transfers: up to $50.00 if you tell us within 60 days.', '-',
              'Tell us the dollar amount of the suspected error.'),
        _page('Your checking account', 'Daily ledger balances', 'Date', 'Balance ($)', 'Date', 'Balance($)',
              '01/01', '52,757.27', '01/13', '75,922.91', '01/02', '48,374.27'),
        _page('Check images', 'Account number: #### #### ####',
              'Check number: 637   !  Amount:  $1,700.00', 'Check number: 639   !  Amount:  $528.00',
              'continued on the next page'),
        'This page intentionally left blank\n' + HEADER + '\nPage 6 of 12',
    ]


@when('the statement is parsed')
def _(ctx):
    ctx['res'] = B.parse_file(ctx['fmt'], ctx['pages'])


@when('the statement is reconciled')
def _(ctx):
    ctx['res'] = B.parse_file(ctx['fmt'], ctx['pages'])


@when('the statement is parsed and the contractor lookup is built')
def _(ctx):
    ctx['res'] = B.parse_file(ctx['fmt'], ctx['pages'])
    txns = B.apply_register(ctx['res']['transactions'], None)
    ctx['table'] = cl.build_contractor_table(txns)


@when('the statement is parsed and the register is applied')
def _(ctx):
    ctx['res'] = B.parse_file(ctx['fmt'], ctx['pages'])
    B.apply_register(ctx['res']['transactions'], ctx['register'])


@then('the period is 2026-01-01 to 2026-01-31')
def _(ctx):
    import extract_boa_txns as boa
    assert boa.parse_period('\n'.join(ctx['pages'])) == (date(2026, 1, 1), date(2026, 1, 31))
    assert B.parse_file(ctx['fmt'], ctx['pages'])['transactions'] == []


@then(parsers.re(r'there are 2 rows in ' + q('sec') + r': (?P<d1>[\d-]+) (?P<a1>[\d.]+) and '
                 r'(?P<d2>[\d-]+) (?P<a2>[\d.]+)'))
def _(ctx, sec, d1, a1, d2, a2):
    got = [(t['date'].isoformat(), t['amount']) for t in _rows(ctx, sec)]
    assert got == [(d1, float(a1)), (d2, float(a2))], ctx['res']


@then(parsers.re(q('sec') + r' reconciles: printed (?P<p>[\d.]+) = extracted (?P<e>[\d.]+)'))
def _(ctx, sec, p, e):
    assert ctx['res']['totals'][sec] == (float(p), float(e), True), ctx['res']['totals']


@then(parsers.re(r'there is 1 row in ' + q('sec') + r' with amount (?P<a>-[\d.]+)'))
def _(ctx, sec, a):
    rows = _rows(ctx, sec)
    assert [t['amount'] for t in rows] == [float(a)], ctx['res']
    assert ctx['res']['unparsed'] == []


@then(parsers.re('its description ends with ' + q('tail')))
def _(ctx, tail):
    assert ctx['res']['transactions'][0]['description'].endswith(tail)


@then(parsers.re('the lookup has one row ' + q('name') + r', (?P<n>\d+) payment, total (?P<total>[\d.]+), '
                 'rails ' + q('rails')))
def _(ctx, name, n, total, rails):
    assert len(ctx['table']) == 1, ctx['table']
    row = ctx['table'][0]
    assert (row['vendor_name'], row['payments'], row['total'], row['rails']) == \
        (name, int(n), float(total), rails)


@then(parsers.re(r'there are 2 rows in ' + q('sec') + ' and no row for the subtotal'))
def _(ctx, sec):
    rows = _rows(ctx, sec)
    assert [t['amount'] for t in rows] == [-54.09, -84.27], ctx['res']
    assert rows[0]['description'].endswith('XXXX XXXX XXXX 7014')
    assert ctx['res']['unparsed'] == []


@then(parsers.re(r'the "Checks" rows are ' + q('c1') + r' (?P<a1>-[\d.]+) on (?P<d1>[\d-]+), '
                 + q('c2') + r' (?P<a2>-[\d.]+) on (?P<d2>[\d-]+) and '
                 + q('c3') + r' (?P<a3>-[\d.]+) on (?P<d3>[\d-]+)'))
def _(ctx, c1, a1, d1, c2, a2, d2, c3, a3, d3):
    got = [(t['description'], t['amount'], t['date'].isoformat()) for t in _rows(ctx, 'Checks')]
    assert got == [(c1, float(a1), d1), (c2, float(a2), d2), (c3, float(a3), d3)], ctx['res']


@then(parsers.re(r"check (?P<no>\d+)'s description is " + q('payee')))
def _(ctx, no, payee):
    t = _rows(ctx, 'Checks')[0]
    assert (t['description'], t['status']) == (payee, 'payee filled')


@then('no row or unparsed line comes from the marketing text')
def _(ctx):
    assert [t['amount'] for t in ctx['res']['transactions']] == [-250.0], ctx['res']
    assert ctx['res']['unparsed'] == []
    assert all(ok for _, _, ok in ctx['res']['totals'].values()), ctx['res']['totals']


@then('the balance check passes: 52757.27 + 57321.92 - 27580.63 - 27333.00 - 0.00 = 55165.56')
def _(ctx):
    totals = ctx['res']['totals']
    assert totals['Ending balance'] == (55165.56, 55165.56, True), totals
    for sec, amt in (('Deposits & Credits', 57321.92), ('Withdrawals', 27580.63), ('Checks', 27333.0)):
        assert totals[sec] == (amt, amt, True), totals


@then('they give no rows and no unparsed lines')
def _(ctx):
    assert ctx['res']['transactions'] == [] and ctx['res']['unparsed'] == [], ctx['res']

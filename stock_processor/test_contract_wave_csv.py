#!/usr/bin/env python3
"""
The Wave CSV Contract (features/wave_csv/*.feature) run with pytest-bdd.

Steps drive the real code: bank_statements.parse_file with format 'Wave transactions CSV' (the CSV text
is one page), apply_register, contractor_lookup. All names are invented (ACME, KLMN).

Usage (Windows python, from stock_processor):
  python -m pytest test_contract_wave_csv.py
"""
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

import bank_statements as B
import contractor_lookup as cl

scenarios('features/wave_csv')


def q(name):
    return r'"(?P<{}>[^"]*)"'.format(name)


@pytest.fixture
def ctx():
    return {'fmt': None, 'csv': '', 'register': None}


@given(parsers.re('the statement format ' + q('fmt')))
def _(ctx, fmt):
    ctx['fmt'] = fmt


@given('the CSV')
def _(ctx, docstring):
    ctx['csv'] = docstring


@given(parsers.re(r'the check register has (?P<no>\d+) paid to ' + q('payee') + r' for (?P<amt>[\d.]+)'))
def _(ctx, no, payee, amt):
    ctx['register'] = {no: (payee, float(amt))}


@when('the CSV is parsed')
def _(ctx):
    try:
        ctx['res'] = B.parse_file(ctx['fmt'], [ctx['csv']])
    except ValueError as e:
        ctx['err'] = str(e)


@when('the CSV is parsed and the contractor lookup is built')
def _(ctx):
    ctx['res'] = B.parse_file(ctx['fmt'], [ctx['csv']])
    txns = B.apply_register(ctx['res']['transactions'], ctx['register'])
    ctx['table'] = cl.build_contractor_table(txns)


@then('the rows are')
def _(ctx, datatable):
    header, *rows = datatable
    want = [dict(zip(header, r)) for r in rows]
    got = [{'date': t['date'].isoformat(), 'description': t['description'], 'amount': t['amount'],
            'section': t['section']} for t in ctx['res']['transactions']]
    assert got == [{**w, 'amount': float(w['amount'])} for w in want], ctx['res']


@then('nothing is unparsed')
def _(ctx):
    assert ctx['res']['unparsed'] == []


@then(parsers.re('it fails with a message containing ' + q('word')))
def _(ctx, word):
    assert word in ctx.get('err', ''), ctx


@then(parsers.re('the lookup has one row ' + q('name') + r', (?P<n>\d+) payments?, total (?P<total>[\d.]+), '
                 'rails ' + q('rails')))
def _(ctx, name, n, total, rails):
    assert len(ctx['table']) == 1, ctx['table']
    row = ctx['table'][0]
    assert (row['vendor_name'], row['payments'], row['total'], row['rails']) == \
        (name, int(n), float(total), rails)


@then(parsers.re(r'the "Checks" rows are ' + q('d1') + ' with status ' + q('s1') + ' and ' + q('d2')
                 + ' with status ' + q('s2')))
def _(ctx, d1, s1, d2, s2):
    got = [(t['description'], t['status']) for t in ctx['res']['transactions'] if t['section'] == 'Checks']
    assert got == [(d1, s1), (d2, s2)], ctx['res']


@then('there are no rows')
def _(ctx):
    assert ctx['res']['transactions'] == []


@then(parsers.re(r'1 line is unparsed and it contains ' + q('text')))
def _(ctx, text):
    assert len(ctx['res']['unparsed']) == 1 and text in ctx['res']['unparsed'][0], ctx['res']

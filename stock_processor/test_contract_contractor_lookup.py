#!/usr/bin/env python3
"""
The contractor lookup Contract (features/contractor_lookup/*.feature) run with pytest-bdd.

Steps drive the real code: check_register.fill_checks (via bank_statements.apply_register)
fills check payees, then contractor_lookup builds the table and the lookup rows.
All names are invented (ACME, KLMN).

Usage (Windows python, from stock_processor):
  python -m pytest test_contract_contractor_lookup.py
"""
import csv
import io
import os

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

import bank_statements as B
import contractor_lookup as cl

scenarios('features/contractor_lookup')

TODAY = '2026-12-15'


def q(name):
    return r'"(?P<{}>[^"]*)"'.format(name)


def _txn(desc, amount):
    return {'date': '01/05/2026', 'description': desc, 'amount': amount, 'section': 'Withdrawals'}


@pytest.fixture
def ctx(tmp_path):
    return {'txns': [], 'register': None, 'dir': tmp_path, 'folder_before': _folder_state()}


@given('the statement rows')
def _(ctx, datatable):
    header, *rows = datatable
    ctx['txns'] = [_txn(r[header.index('description')], float(r[header.index('amount')])) for r in rows]


@given(parsers.re('the statement rows ' + q('a') + ', ' + q('b') + ' and ' + q('c')))
def _(ctx, a, b, c):
    ctx['txns'] = [_txn(d, -50.0) for d in (a, b, c)]


@given(parsers.re(r'the check register has (?P<no>\d+) paid to ' + q('payee') + r' for (?P<amt>[\d.]+)'))
def _(ctx, no, payee, amt):
    ctx['register'] = {no: (payee, float(amt))}


@given(parsers.re('Zelle payments to ' + q('a') + ' and ' + q('b')))
def _(ctx, a, b):
    ctx['txns'] = [_txn(f'Zelle Payment To {n} Ref {i}01 Conf KLMN{i}77AB', -100.0)
                   for i, n in enumerate((a, b), 1)]


@when('the contractor lookup is built')
def _(ctx):
    B.apply_register(ctx['txns'], ctx['register'])
    ctx['table'] = cl.build_contractor_table(ctx['txns'])
    ctx['lookup'] = cl.lookup_rows(ctx['table'], TODAY)


@then(parsers.re('it has one row ' + q('name') + r', (?P<n>\d+) payments, total (?P<total>[\d.]+), rails '
                 + q('rails')))
def _(ctx, name, n, total, rails):
    assert len(ctx['table']) == 1, ctx['table']
    row = ctx['table'][0]
    assert (row['vendor_name'], row['payments'], row['total'], row['rails']) == \
        (name, int(n), float(total), rails)
    assert len(ctx['lookup']) == 1


@then(parsers.re('its subcategory is ' + q('sub')))
def _(ctx, sub):
    row = ctx['lookup'][0]
    assert row == {'vendor_name': ctx['table'][0]['vendor_name'], 'tag': 'Independent Contractor',
                   'subcategory': sub, 'source': 'contractor_extract', 'date_tagged': TODAY}


@then('it is empty')
def _(ctx):
    assert ctx['table'] == [] and ctx['lookup'] == []


@then(parsers.re('there are two rows and ' + q('name') + ' shows ' + q('shown')))
def _(ctx, name, shown):
    assert [r['vendor_name'] for r in ctx['table']] == ['J Smith', 'John Smith']
    row = next(r for r in ctx['table'] if r['vendor_name'] == name)
    col, val = shown.split(': ', 1)
    assert row[col] == val


@then(parsers.re('the names are ' + q('a') + ', ' + q('b') + ' and ' + q('c')))
def _(ctx, a, b, c):
    assert sorted(r['vendor_name'] for r in ctx['table']) == sorted([a, b, c]), ctx['table']


def _folder_state():
    d = cl.LOOKUPS_DIR
    if not os.path.isdir(d):
        return None
    # names and mtimes only; never printed (real client names)
    return sorted((n, os.path.getmtime(os.path.join(d, n))) for n in os.listdir(d))


@when('the lookup is downloaded')
def _(ctx):
    ctx['download'] = cl.lookup_csv(ctx['lookup'])


@then(parsers.re(r'the download has rows ' + q('a') + r' tagged ' + q('ta')
                 + r' and ' + q('b') + r' tagged ' + q('tb')))
def _(ctx, a, ta, b, tb):
    rows = list(csv.DictReader(io.StringIO(ctx['download'].decode('utf-8-sig'))))
    assert [(r['vendor_name'], r['tag']) for r in rows] == [(a, ta), (b, tb)], rows
    assert list(rows[0]) == cl.LOOKUP_COLS, list(rows[0])


@then('the lookups folder is unchanged')
def _(ctx):
    assert _folder_state() == ctx['folder_before'], 'lookups folder changed'
    assert not hasattr(cl, 'add_to_client_lookup'), 'add_to_client_lookup still exists'

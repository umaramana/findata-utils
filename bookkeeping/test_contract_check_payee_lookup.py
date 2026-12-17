#!/usr/bin/env python3
"""
The check payee lookup Contract (features/check_payee_lookup.feature) run with pytest-bdd.

Steps drive the real code: payee_match.load_matcher_from_uploads reads the uploaded files
(name, bytes) the way the page gets them from st.file_uploader; check_extractor.apply_payee_match
and build_row make the table row. All names are invented (ACME, KLMN).

Usage (Windows python, from bookkeeping):
  python -m pytest test_contract_check_payee_lookup.py
"""
import csv
import io
from pathlib import Path

import pytest
from PIL import Image
from pytest_bdd import given, parsers, scenarios, then, when

import check_extractor as ce
import payee_match as pm

scenarios('features/check_payee_lookup.feature')


def q(name):
    return r'"(?P<{}>[^"]*)"'.format(name)


PAGE = Path(__file__).resolve().parent.parent / 'stock_processor' / 'check_extractor_page.py'


def _lookup_csv(head, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['vendor_name', 'tag', 'subcategory', 'source', 'date_tagged'])
    for r in rows:
        d = dict(zip(head, r))
        w.writerow([d['vendor_name'], d['tag'], '', 'manual', '2026-12-01'])
    return buf.getvalue().encode('utf-8')


@pytest.fixture
def ctx(tmp_path):
    return {'dir': tmp_path, 'uploads': []}


@given(parsers.re(r'an uploaded lookup ' + q('name') + r' with'))
def _(ctx, name, datatable):
    head, *rows = datatable
    ctx['uploads'].append((name, _lookup_csv(head, rows)))


@given('nothing is uploaded')
def _(ctx):
    ctx['uploads'] = []


@given(parsers.re(r'the lookups folder has client ' + q('client') + r' with vendor ' + q('vendor')
                  + r' tagged ' + q('tag')))
def _(ctx, client, vendor, tag, monkeypatch):
    (ctx['dir'] / f'{client}_lookup.csv').write_bytes(_lookup_csv(['vendor_name', 'tag'], [[vendor, tag]]))
    monkeypatch.setattr(pm, 'LOOKUPS_DIR', ctx['dir'])
    monkeypatch.chdir(ctx['dir'])


@given(parsers.re(r'the payee strip reads ' + q('ocr')))
def _(ctx, ocr):
    ctx['ocr'] = ocr


@when('the check is matched against the uploaded files')
def _(ctx):
    fields = {'check_no': '637', 'amount': 1200.0, 'payee': ctx['ocr'], 'value_conf': 0.9}
    matcher = pm.load_matcher_from_uploads(ctx['uploads'])
    ce.apply_payee_match(fields, matcher)
    chk = ce.CheckImage('statement.pdf', 1, 1, Image.new('RGB', (10, 10), 'white'))
    ctx['row'] = ce.build_row(chk, fields)


@then(parsers.re(r'the Payee is ' + q('payee')))
def _(ctx, payee):
    assert ctx['row']['Payee'] == payee, ctx['row']


@then('the Payee is blank')
def _(ctx):
    assert ctx['row']['Payee'] == '', ctx['row']


@then(parsers.re(r'Payee \(OCR\) is ' + q('ocr')))
def _(ctx, ocr):
    assert ctx['row'].get('Payee (OCR)') == ocr, ctx['row']


@then(parsers.re(r'the Flag says ' + q('text')))
def _(ctx, text):
    assert text in ctx['row']['Flag'], ctx['row']


@then('the Flag does not mention the payee')
def _(ctx):
    flag = ctx['row']['Flag'].lower()
    assert 'payee' not in flag and 'vendor' not in flag, ctx['row']


@then('the Check Extractor page has no client picker and does not load or save lookups by client')
def _():
    src = PAGE.read_text(encoding='utf-8')
    for banned in ('list_clients', 'load_matcher(', 'save_aliases', 'ck_client'):
        assert banned not in src, banned

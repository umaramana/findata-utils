#!/usr/bin/env python3
"""
The compare Contract (features/compare/*.feature) run as tests with pytest-bdd.

The Drake return is faked (compare.extract_drake_lines returns the Background amounts); extraction is
faked (each scenario says what was extracted). The driver scenarios write small synthetic PDFs with fitz.
All names are invented (ACME, KLMN).

Usage (WSL, from review/):
  .venv/bin/python -m pytest test_contract_compare.py
"""
import json
import re
import sys
from pathlib import Path

import fitz
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

import compare
import drake
import eligibility
import extract
import redact
import report

scenarios('features/compare/01_incomplete_lines.feature')
scenarios('features/compare/02_unread_lines.feature')

# Line names in the feature files -> compare.py categories.
_LINE = {
    "wages": "wages",
    "federal withholding": "federal_withholding_w2",
    "tax-exempt interest": "tax_exempt_interest",
    "taxable interest": "taxable_interest",
    "ordinary dividends": "ordinary_dividends",
}
# Field names a fake extraction returns per line (aliases compare.py already knows).
_FIELD = {
    "wages": "box_1_wages",
    "federal withholding": "box_2_federal_withheld",
    "tax-exempt interest": "box_8_tax_exempt_interest",
    "taxable interest": "box_1_interest_income",
    "ordinary dividends": "box_1a_ordinary_dividends",
    "savings bond interest": "box_3_us_savings_bonds_treasury_interest",
    "state income tax": "box_17_state_income_tax",
}


def _result(name, fields):
    return extract.ExtractionResult(form_type=extract.guess_form_type(name) or "unknown", source_file=name,
                                    extraction_mode="local", extraction_time_ms=1,
                                    fields=dict(fields))


def _pdf(path, lines):
    doc = fitz.open()
    page = doc.new_page()
    for i, line in enumerate(lines):
        page.insert_text((72, 100 + i * 20), line, fontsize=11)
    doc.save(path)
    doc.close()


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    c = {'tmp': tmp_path, 'drake': {}, 'extracted': [], 'skipped': [], 'rows': None, 'html': None,
         'fake_fields': {}, 'extract_calls': [], 'screen_calls': []}
    monkeypatch.setattr(compare, 'extract_drake_lines', lambda _path: dict(c['drake']))
    return c


# ── Given ────────────────────────────────────────────────────────────────────────

@given('the Drake return shows')
def drake_shows(ctx, datatable):
    for line, amount in datatable[1:]:
        ctx['drake'][_LINE[line]] = float(amount)


@given(parsers.re(r'"(?P<name>[^"]+)" was extracted with (?P<rest>.+)$'))
def extracted_with(ctx, name, rest):
    ctx['extracted'].append(_parsed_result(name, rest))


def _parsed_result(name, rest):
    """'<line> N' | '<line> null' (blank on the form) | '<line> rejected' | '<line> not returned'."""
    fields, rejected, not_returned = {}, [], []
    for part in rest.split(' and '):
        m = re.fullmatch(r'(.+?) (\d+|null|rejected|not returned)', part.strip())
        field_name, what = _FIELD[m.group(1)], m.group(2)
        if what == "not returned":
            not_returned.append(field_name)
        elif what in ("null", "rejected"):
            fields[field_name] = None
            if what == "rejected":
                rejected.append(field_name)
        else:
            fields[field_name] = float(what)
    result = _result(name, fields)
    result.verification_failures, result.not_returned = rejected, not_returned
    result.page_routes = ["text"]
    return result


@given(parsers.re(r'"(?P<name>[^"]+)" was extracted from page 1 with (?P<rest>.+), page 2 UNREAD$'))
def extracted_page_1(ctx, name, rest):
    result = _parsed_result(name, rest)
    result.page_routes = ["text", "image"]
    result.unread_pages = [{"source_file": name, "page": 2, "reason": "no text layer"}]
    ctx['extracted'].append(result)


@given(parsers.parse('"{name}" was UNREAD (no page has a text layer)'))
def unread_no_text(ctx, name):
    result = _result(name, {})
    result.page_routes = ["image"]
    result.unread_pages = [{"source_file": name, "page": 1, "reason": "no text layer"}]
    ctx['extracted'].append(result)


@given(parsers.parse('"{name}" was UNREAD (the file cannot be opened)'))
def unread_cannot_open(ctx, name):
    ctx['skipped'].append({"source_file": name, "status": "UNREAD", "reason": "file cannot be opened",
                           "form": extract.guess_form_type(name)})


@given(parsers.parse('"{name}" failed (extraction raised an error)'))
def failed_extraction(ctx, name):
    ctx['skipped'].append({"source_file": name, "status": "failed", "reason": "extraction error",
                           "form": extract.guess_form_type(name)})


@given(parsers.parse('"{name}" was skipped as "{reason}"'))
def skipped_as(ctx, name, reason):
    ctx['skipped'].append({"source_file": name, "reason": reason})


@given(parsers.parse('the line map file says "{key}" feeds ordinary dividends only'))
def line_map_file(ctx, monkeypatch, key):
    data = json.loads(Path(compare.LINE_MAP_PATH).read_text(encoding="utf-8"))
    data["feeds"][key] = ["3b"]
    path = ctx['tmp'] / "line_map.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(compare, 'LINE_MAP_PATH', path)


@given(parsers.parse('a docs folder with a standalone 1099-INT "{int_name}" and a consolidated 1099 "{cons_name}"'))
def docs_folder(ctx, int_name, cons_name):
    docs = ctx['tmp'] / "docs"
    docs.mkdir()
    _pdf(docs / int_name, ["Form 1099-INT Interest Income", "Box 1  Interest income:  1,500.00"])
    _pdf(docs / cons_name, ["Consolidated Form 1099", "Form 1099-B Proceeds From Broker Transactions"])
    ctx['docs'] = docs


@given(parsers.parse('extraction is faked to return taxable interest {amount:d} for "{name}"'))
def fake_extraction(ctx, amount, name):
    ctx['fake_fields'][name] = {_FIELD["taxable interest"]: float(amount)}


# ── When ─────────────────────────────────────────────────────────────────────────

@when('the documents are compared to the return')
def compare_docs(ctx):
    ctx['rows'] = compare.compare(ctx['extracted'], ctx['tmp'] / "return.pdf", skipped=ctx['skipped'])


@when('the HTML report is written')
def write_report(ctx):
    out = ctx['tmp'] / "report.html"
    report.build_report(run_meta={"mode": "local"}, redaction_results=[],
                        extractions_by_mode={"local": ctx['extracted']}, unread=[],
                        comparisons_by_mode={"local": ctx['rows']}, ab_rows=None, out_path=out)
    ctx['html'] = out.read_text(encoding="utf-8")


def _spy_drivers(ctx, monkeypatch):
    real_screen = eligibility.screen

    def screen(paths):
        ctx['screen_calls'].append([Path(p).name for p in paths])
        return real_screen(paths)

    def fake_extract(red_or_path, *a, **k):
        name = Path(getattr(red_or_path, 'source_file', red_or_path)).name
        ctx['extract_calls'].append(name)
        return _result(name, ctx['fake_fields'].get(name, {}))

    real_compare = compare.compare

    def spy_compare(extractions, drake_path, skipped=None, **kw):
        ctx['rows'] = real_compare(extractions, drake_path, skipped=skipped, **kw)
        return ctx['rows']

    monkeypatch.setattr(eligibility, 'screen', screen)
    monkeypatch.setattr(extract, 'extract_local', fake_extract)
    monkeypatch.setattr(extract, 'extract_api', fake_extract)
    monkeypatch.setattr(compare, 'compare', spy_compare)
    ctx['drake'].update({"taxable_interest": 1900.0})


@when('run.py runs on the folder')
def run_py(ctx, monkeypatch):
    import run
    _spy_drivers(ctx, monkeypatch)
    drake_pdf = ctx['tmp'] / "return.pdf"
    _pdf(drake_pdf, ["Form 1040"])
    monkeypatch.setattr(extract, 'resolve_local_vision_model', lambda url, override=None: "acme-vision:1b")
    monkeypatch.setattr(redact, 'redact_folder', lambda src, out, names, ssns: [
        redact.RedactionResult(p.name, p, "OK") for p in sorted(Path(src).glob("*.pdf"))])
    monkeypatch.setattr(sys, 'argv', ["run.py", "--docs", str(ctx['docs']), "--drake", str(drake_pdf),
                                      "--mode", "local", "--output", str(ctx['tmp'] / "out")])
    run.main()


@when('check4_run.py runs on the folder')
def check4_py(ctx, monkeypatch):
    import anthropic
    import check4_run
    from types import SimpleNamespace
    _spy_drivers(ctx, monkeypatch)
    drake_pdf = ctx['tmp'] / "return.pdf"
    _pdf(drake_pdf, ["Form 1040"])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "acme-test-key")
    monkeypatch.setattr(drake, 'parse_drake', lambda p: SimpleNamespace())
    monkeypatch.setattr(drake, 'verify_arithmetic', lambda r: SimpleNamespace(status="PASS", lines_with_values=1))
    monkeypatch.setattr(check4_run, 'gate', lambda path, ocr_verify=True: redact.RedactionResult(path.name, path, "OK"))
    monkeypatch.setattr(anthropic, 'Anthropic', lambda *a, **k: object())
    monkeypatch.setattr(sys, 'argv', ["check4_run.py", "--docs", str(ctx['docs']), "--drake", str(drake_pdf),
                                      "--out", str(ctx['tmp'] / "out")])
    check4_run.main()


# ── Then ─────────────────────────────────────────────────────────────────────────

def _row(ctx, line):
    return next(r for r in ctx['rows'] if r.category == _LINE[line])


@then(parsers.parse('the {line} row lists skipped "{label}" with reason "{reason}"'))
def row_lists_skipped(ctx, line, label, reason):
    assert (label, reason) in _row(ctx, line).skipped


@then(parsers.parse('the {line} row is INCOMPLETE'))
def row_incomplete(ctx, line):
    assert _row(ctx, line).status == "INCOMPLETE"


@then(parsers.parse('the {line} row says "{text}"'))
def row_says(ctx, line, text):
    assert _row(ctx, line).note == text


@then('all five rows are INCOMPLETE')
def all_incomplete(ctx):
    assert [r.status for r in ctx['rows']] == ["INCOMPLETE"] * 5


@then('the rows are')
def rows_are(ctx, datatable):
    got = {line: _row(ctx, line).status for line, _ in datatable[1:]}
    assert got == {line: status for line, status in datatable[1:]}


def _comparison_section(html):
    start = html.index("Step 2 - Comparison results")
    return html[start:html.index("</section>", start)]


def _report_row(ctx, line):
    label = compare.CATEGORY_LABELS[_LINE[line]]
    section = _comparison_section(ctx['html'])
    return next(tr for tr in section.split("<tr>") if tr.startswith(f"<td>{label}</td>"))


@then(parsers.parse('the {line} row in the report has the INCOMPLETE badge, not the FLAG badge'))
def report_incomplete_badge(ctx, line):
    tr = _report_row(ctx, line)
    assert "badge-incomplete" in tr and ">INCOMPLETE<" in tr
    assert "badge-bad" not in tr and ">FLAG<" not in tr


@then(parsers.parse('the {line} row in the report has the FLAG badge'))
def report_flag_badge(ctx, line):
    tr = _report_row(ctx, line)
    assert "badge-bad" in tr and ">FLAG<" in tr


@then(parsers.parse('the comparison section of the report does not contain "{text}"'))
def report_section_lacks(ctx, text):
    assert text not in _comparison_section(ctx['html'])


@then('the shared eligibility gate was called once, with both documents')
def gate_called_once(ctx):
    assert len(ctx['screen_calls']) == 1
    assert sorted(ctx['screen_calls'][0]) == sorted(p.name for p in ctx['docs'].glob("*.pdf"))


@then(parsers.parse('"{name}" was not extracted'))
def not_extracted(ctx, name):
    assert name not in ctx['extract_calls']

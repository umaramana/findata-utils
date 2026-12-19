#!/usr/bin/env python3
"""
The run.py Contract (features/run/*.feature) run as tests with pytest-bdd.

run.py is called with small synthetic text PDFs (fitz). The redactor, the extractors, the eligibility
gate and the Drake lines are fakes that record their calls. All names are invented (ACME, KLMN).

Usage (WSL, from review/):
  .venv/bin/python -m pytest test_contract_run.py
"""
import re
import sys
from pathlib import Path

import fitz
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

import compare
import eligibility
import extract
import redact

scenarios('features/run/01_local_no_redaction.feature')
scenarios('features/run/02_progress.feature')
scenarios('features/run/03_several_w2_guard.feature')
scenarios('features/run/04_split_by_ein.feature')
scenarios('features/run/05_document_numbers.feature')
scenarios('features/run/06_redaction_categories.feature')
scenarios('features/run/07_combined_file_guard.feature')
scenarios('features/run/08_eligibility_titles.feature')
scenarios('features/run/09_redaction_blocked.feature')

_PROGRESS = re.compile(r"^doc \d+/\d+ done, ")
_TIME = re.compile(r"(?<=done, )[^,]+(?=, )")


def _pdf(path, lines):
    doc = fitz.open()
    page = doc.new_page()
    for i, line in enumerate(lines):
        page.insert_text((72, 100 + i * 20), line, fontsize=11)
    doc.save(path)
    doc.close()


_COPIES = ["Copy B", "Copy C", "Copy 2", "Copy D"]
_LINE = {"wages": "wages", "federal withholding": "federal_withholding_w2",
         "taxable interest": "taxable_interest"}


def _w2_page(ein, box1, designator):
    """Lines of one synthetic W-2 page; None leaves the EIN or box 1 off the page."""
    return ["Form W-2 Wage and Tax Statement", f"b Employer identification number {ein or ''}".rstrip(),
            "c Employer's name ACME Synthetic Co",
            f"1 Wages, tips, other compensation {box1 or ''}".rstrip(), designator]


def _pages_pdf(path, pages):
    """pages: list of line lists; None = a page with no text layer (a drawn box only)."""
    doc = fitz.open()
    for lines in pages:
        page = doc.new_page()
        if lines is None:
            page.draw_rect(fitz.Rect(72, 72, 300, 200), color=(0, 0, 0), fill=(0.5, 0.5, 0.5))
            continue
        for i, line in enumerate(lines):
            page.insert_text((72, 100 + i * 20), line, fontsize=11)
    doc.save(path)
    doc.close()


def _two_w2s(path):
    _pages_pdf(path, [_w2_page("12-3456789", "75000.00", "Copy B"), _w2_page("12-3456789", "50000.00", "Copy B")])


def _result(name, mode, kind="extracted", fields=None):
    r = extract.ExtractionResult(form_type=extract.guess_form_type(name) or "unknown", source_file=name,
                                 extraction_mode=mode, extraction_time_ms=1, fields=dict(fields or {}),
                                 page_routes=["text"])
    if kind == "reduced confidence":
        r.field_confidence = {"box_1_wages": "reduced"}
    elif kind == "partial":
        r.page_routes = ["text", "image"]
        r.unread_pages = [{"source_file": name, "page": 2, "reason": "no text layer"}]
    elif kind == "UNREAD":
        r.page_routes = ["image"]
        r.unread_pages = [{"source_file": name, "page": 1, "reason": "no text layer"}]
    return r


def _answer(ctx, name, mode):
    kind = ctx['behaviour'].get(name, "extracted")
    if kind == "unopenable":
        raise extract.UnreadableDocument("synthetic: cannot open")
    if kind == "error":
        raise RuntimeError("synthetic extraction error")
    return _result(name, mode, kind, ctx['fields'].get(name))


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    c = {'tmp': tmp_path, 'docs': tmp_path / "docs", 'out': tmp_path / "out", 'calls': [],
         'stdout': "", 'stderr': "", 'exit': None, 'behaviour': {}, 'fields': {}, 'gate_skips': set(),
         'drake': {}, 'rows': None}
    c['docs'].mkdir()
    monkeypatch.setattr(compare, 'extract_drake_lines', lambda _path: dict(c['drake']))
    return c


# ── Given ────────────────────────────────────────────────────────────────────────

@given(parsers.parse('the documents "{names}"'))
def documents(ctx, names):
    for name in [n.strip() for n in names.split(",")]:
        _pdf(ctx['docs'] / name, ["ACME synthetic document"])
    ctx['names'] = [n.strip() for n in names.split(",")]


@given(parsers.parse('every extraction returns state "{state}"'))
def every_extraction(ctx, state):
    assert state == "extracted"


_OUTCOME = {
    'returns state "extracted"': "extracted",
    'returns state "reduced confidence"': "reduced confidence",
    'returns state "partial" with some page read': "partial",
    'has every page UNREAD (no text layer)': "UNREAD",
    'raises UnreadableDocument (file cannot be open)': "unopenable",
    'raises any other error': "error",
    'is skipped by the eligibility gate': "gate",
    'is skipped by the W-2 guard (not handled)': "guard",
}


@given(parsers.re(r'the extraction (?P<outcome>(?!of ).+)$'))
def the_extraction(ctx, outcome):
    kind = _OUTCOME[outcome]
    for name in ctx['names']:
        if kind == "guard":
            _two_w2s(ctx['docs'] / name)
        elif kind == "gate":
            ctx['gate_skips'].add(name)
        else:
            ctx['behaviour'][name] = kind


@given(parsers.parse('the extraction of "{name}" returns {field} = {amount:f}'))
def extraction_returns(ctx, name, field, amount):
    ctx['fields'][name] = {field: amount}


@given(parsers.parse('the extraction of "{name}" raises any other error'))
def extraction_of_raises(ctx, name):
    ctx['behaviour'][name] = "error"


@given(parsers.parse('"{name}" is skipped by the eligibility gate'))
def gate_skips(ctx, name):
    ctx['gate_skips'].add(name)


@given(parsers.parse('the return has wages {wages:d} and federal withholding {fed:d}'))
def return_wages(ctx, wages, fed):
    ctx['drake'].update(wages=float(wages), federal_withholding_w2=float(fed))


@given(parsers.parse('the return has taxable interest {amount:d}'))
def return_interest(ctx, amount):
    ctx['drake']['taxable_interest'] = float(amount)


@given(parsers.parse('the document "{name}" with W-2 pages "{pages}"'))
def document_w2_pages(ctx, name, pages):
    spec = []
    for k, part in enumerate(pages.split(" / ")):
        ein, box1 = part.split(" ", 1)
        spec.append(_w2_page(None if ein == "(no" else ein,
                             None if "(no box 1)" in part else part.split()[-1], _COPIES[k]))
    _pages_pdf(ctx['docs'] / name, spec)


@given(parsers.parse('the document "{name}" with pages "{pages}"'))
def document_pages(ctx, name, pages):
    spec = []
    for part in pages.split(" / "):
        if part == "(image)":
            spec.append(None)
        elif part.startswith("W-2 "):
            _, ein, box1, designator = part.split(" ", 3)
            spec.append(_w2_page(ein, box1, designator))
        else:
            spec.append([part])
    _pages_pdf(ctx['docs'] / name, spec)


@given(parsers.parse('the document "{name}" with pages:'))
def document_pages_table(ctx, name, datatable):
    pages = {}
    for page, line in datatable[1:]:
        pages.setdefault(page, []).append(line)
    _pages_pdf(ctx['docs'] / name, list(pages.values()))


@given(parsers.parse('the document "{name}" whose extraction gives taxable interest {amount:d}'))
def document_interest(ctx, name, amount):
    _pages_pdf(ctx['docs'] / name, [["Form 1099-INT Interest Income", "Copy B"]])
    ctx['fields'][name] = {"box_1_interest_income": float(amount)}


@given(parsers.parse('the document "{name}" with W-2 pages:'))
def document_w2_table(ctx, name, datatable):
    head, rows = datatable[0], datatable[1:]
    spec = []
    for k, row in enumerate(rows):
        cell = dict(zip(head, row))
        ein = None if cell["EIN"] == "(none)" else cell["EIN"]
        lines = _w2_page(ein, cell["box 1"], cell.get("copy", _COPIES[k]))
        if "box 2" in cell:
            lines.insert(4, f"2 Federal income tax withheld {cell['box 2']}")
        if "state row" in cell:
            state, wages = cell["state row"].split()
            lines.insert(4, f"15 State {state} 16 State wages, tips, etc. {wages}")
        spec.append(lines)
    _pages_pdf(ctx['docs'] / name, spec)
    ctx['split'] = True
    ctx['split_spec'] = spec


@given(parsers.parse('the extraction of the pages for EIN "{ein}" fails'))
def split_group_fails(ctx, ein):
    ctx.setdefault('fail_eins', set()).add(ein)


@given(parsers.parse('the return has wages {wages:d}'))
def return_wages_only(ctx, wages):
    ctx['drake']['wages'] = float(wages)


def _split_answer(ctx, pdf):
    """Fake extraction of a W-2 PDF from its text: EINs, box 1, box 2; records the pages kept after dedup."""
    tokens = extract.extract_page_tokens(pdf)
    routes = [extract._page_route(t) for t in tokens]
    kept = len(tokens) - len(extract._drop_copy_pages(tokens, routes, [None] * len(tokens))[3])
    with fitz.open(pdf) as doc:
        text = "\n".join(page.get_text() for page in doc)
    eins = sorted(set(re.findall(r"\b\d{2}-\d{7}\b", text)))
    ctx['calls'].append(("local", Path(pdf), kept, eins))
    if set(eins) & ctx.get('fail_eins', set()):
        raise RuntimeError("synthetic extraction error")
    box1 = re.search(r"compensation ([\d.]+)", text)
    box2 = re.search(r"withheld ([\d.]+)", text)
    fields = {"box_1_wages": float(box1.group(1)) if box1 else None}
    if box2:
        fields["box_2_federal_withheld"] = float(box2.group(1))
    return extract.ExtractionResult(form_type="W-2", source_file=Path(pdf).name, extraction_mode="local",
                                    extraction_time_ms=1, fields=fields, page_routes=["text"])


# ── When ─────────────────────────────────────────────────────────────────────────

def _run(ctx, monkeypatch, capsys, mode, names_ssns=True):
    import anthropic
    import run
    calls = ctx['calls']

    def fake_redact(src, out, names, ssns):
        calls.append(("redact",))
        Path(out).mkdir(parents=True, exist_ok=True)
        found = ctx.get('redaction', {})
        results = []
        for p in sorted(Path(src).glob("*.pdf")):
            counts, leftovers = found.get(p.name, ({}, []))
            status = ctx.get('redaction_status', {}).get(p.name, "FAIL" if leftovers else "OK")
            results.append(redact.RedactionResult(p.name, Path(out) / p.name, status,
                                                  dict(counts), [], [], list(leftovers)))
        return results

    def fake_local(pdf, *a, **k):
        if ctx.get('split') and Path(pdf).name not in ctx.get('names', []):
            return _split_answer(ctx, pdf)
        calls.append(("local", Path(pdf)))
        return _answer(ctx, Path(pdf).name, "local")

    real_api = extract.extract_api

    def fake_api(redaction, client, *a, **k):
        if redaction.status != "OK":
            return real_api(redaction, client)  # the real gate refuses before any call
        calls.append(("api", redaction))
        return _answer(ctx, redaction.source_file, "api")

    real_classify = eligibility.classify
    monkeypatch.setattr(eligibility, 'screen', lambda paths: [
        (Path(p), "synthetic: not eligible" if Path(p).name in ctx['gate_skips'] else real_classify(Path(p)))
        for p in paths])
    monkeypatch.setattr(redact, 'redact_folder', fake_redact)
    monkeypatch.setattr(extract, 'extract_local', fake_local)
    monkeypatch.setattr(extract, 'extract_api', fake_api)
    monkeypatch.setattr(extract, 'resolve_local_vision_model', lambda url, override=None: "acme-vision:1b")
    monkeypatch.setattr(anthropic, 'Anthropic', lambda *a, **k: object())
    drake_pdf = ctx['tmp'] / "return.pdf"
    _pdf(drake_pdf, ["Form 1040"])
    argv = ["run.py", "--docs", str(ctx['docs']), "--drake", str(drake_pdf), "--mode", mode,
            "--output", str(ctx['out'])]
    if names_ssns:
        argv += ["--names", "Acme Person", "--ssns", "000-00-0000"]
    monkeypatch.setattr(sys, 'argv', argv)
    real_compare = compare.compare

    def spy_compare(*a, **k):
        ctx['rows'] = real_compare(*a, **k)
        return ctx['rows']
    monkeypatch.setattr(compare, 'compare', spy_compare)
    try:
        run.main()
    except SystemExit as e:
        ctx['exit'] = e.code
    captured = capsys.readouterr()
    ctx['stdout'], ctx['stderr'] = captured.out, captured.err


def _progress_lines(ctx):
    return [line for line in ctx['stderr'].splitlines() if _PROGRESS.match(line)]


@when(parsers.parse('run.py runs with --mode {mode} and no --names and no --ssns'))
def run_no_names(ctx, monkeypatch, capsys, mode):
    _run(ctx, monkeypatch, capsys, mode, names_ssns=False)


@when(parsers.re(r'run\.py runs with --mode (?P<mode>\w+)$'))
def run_mode(ctx, monkeypatch, capsys, mode):
    _run(ctx, monkeypatch, capsys, mode)


# ── Then ─────────────────────────────────────────────────────────────────────────

@then('redact.redact_folder is not called')
def redact_not_called(ctx):
    assert ("redact",) not in ctx['calls']


@then(parsers.parse('the output folder has no "{name}" folder'))
def no_folder(ctx, name):
    assert not (ctx['out'] / name).exists()


@then(parsers.parse('the console has no "{text}" line'))
def console_lacks(ctx, text):
    assert not any(line.startswith(text) for line in ctx['stdout'].splitlines())


@then('the report is written')
def report_written(ctx):
    assert (ctx['out'] / "review_report.html").is_file()


@then(parsers.parse('extract_local is called with the original "{a}" and "{b}" from --docs'))
def local_reads_originals(ctx, a, b):
    paths = [c[1] for c in ctx['calls'] if c[0] == "local"]
    assert paths == [ctx['docs'] / a, ctx['docs'] / b]


@then('the run does not stop with an error')
def no_error_exit(ctx):
    assert ctx['exit'] in (None, 0)


@then('redact.redact_folder is called once, before any extraction')
def redact_first(ctx):
    kinds = [c[0] for c in ctx['calls']]
    assert kinds.count("redact") == 1 and kinds[0] == "redact"


@then('extract_api is given the redacted result for each document')
def api_gets_redacted(ctx):
    given_ = [c[1] for c in ctx['calls'] if c[0] == "api"]
    assert sorted(r.source_file for r in given_) == sorted(p.name for p in ctx['docs'].glob("*.pdf"))
    assert all(isinstance(r, redact.RedactionResult) and r.status == "OK" for r in given_)


@then('stderr has exactly these lines, with any time:')
def stderr_exactly(ctx, datatable):
    assert [_TIME.sub("<time>", line) for line in _progress_lines(ctx)] == [row[0] for row in datatable]


@then(parsers.parse('each time matches "{pattern}"'))
def each_time_matches(ctx, pattern):
    times = [_TIME.search(line).group(0) for line in _progress_lines(ctx)]
    assert times and all(re.match(pattern, t) for t in times)


@then(parsers.parse('stderr has the line "{line}"'))
def stderr_has_line(ctx, line):
    assert line in [_TIME.sub("<time>", l) for l in _progress_lines(ctx)]


@then('no stderr progress line contains "acme", "klmn", ".pdf" or "75000"')
def no_names_or_values(ctx):
    lines = _progress_lines(ctx)
    assert lines and not any(bad in l.lower() for l in lines for bad in ("acme", "klmn", ".pdf", "75000"))


@then(parsers.parse('stderr has {n:d} progress lines: {expected}'))
def stderr_n_lines(ctx, n, expected):
    want = re.findall(r'"([^"]+)"', expected)
    got = [l.split(" done,")[0] for l in _progress_lines(ctx)]
    assert len(got) == n and got == want


def _local_calls(ctx, name):
    return [c for c in ctx['calls'] if c[0] == "local" and c[1].name == name]


@then(parsers.re(r'the file is (?P<outcome>.+)$'))
def the_file_is(ctx, outcome):
    pdfs = sorted(ctx['docs'].glob("*.pdf"))
    name = pdfs[0].name
    if outcome == "not handled":
        assert _local_calls(ctx, name) == []
        assert "doc 1/1 done, <time>, skipped" in [_TIME.sub("<time>", l) for l in _progress_lines(ctx)]
        return
    m = re.fullmatch(r'extracted once, (nothing dropped|pages? ([\d and]+) dropped as (?:a )?cop(?:y|ies))', outcome)
    assert m, outcome
    want = [] if m.group(1) == "nothing dropped" else [int(n) - 1 for n in re.findall(r'\d+', m.group(2))]
    calls = _local_calls(ctx, name)
    assert len(calls) == 1 and calls[0][1] == ctx['docs'] / name
    tokens = extract.extract_page_tokens(calls[0][1])
    routes = [extract._page_route(t) for t in tokens]
    assert extract._drop_copy_pages(tokens, routes, [None] * len(tokens))[3] == want


@then(parsers.parse('extract_local is not called for "{name}"'))
def local_not_called(ctx, name):
    assert _local_calls(ctx, name) == []


@then(parsers.parse('the {line} row is "{text}"'))
def row_is(ctx, line, text):
    row = next(r for r in ctx['rows'] if r.category == _LINE[line])
    assert (row.note if text.startswith("INCOMPLETE") else row.status) == text


def _split_calls(ctx):
    return [c for c in ctx['calls'] if c[0] == "local"]


@then('extract_local is called twice, once per EIN, each time with one page')
def called_per_ein(ctx):
    calls = _split_calls(ctx)
    assert len(calls) == 2
    assert all(c[1].parent != ctx['docs'] and c[2] == 1 and len(c[3]) == 1 for c in calls)
    assert calls[0][3] != calls[1][3]


@then('extract_local is called once, with one page')
def called_once_one_page(ctx):
    calls = _split_calls(ctx)
    assert len(calls) == 1 and calls[0][2] == 1


@then(parsers.re(r'the (?P<line>.+?) row is "(?P<status>\w+)" with (?P<n>\d+) W-2s? contributing$'))
def row_with_contributors(ctx, line, status, n):
    row = next(r for r in ctx['rows'] if r.category == _LINE[line])
    assert row.status == status
    sources = [src for src, _f, _v in row.contributions]
    assert len(sources) == int(n)
    if int(n) > 1:
        assert sources == [f"acme_w2.pdf (employer {k} of {n})" for k in range(1, int(n) + 1)]


@then('no temporary PDF is left on disk')
def no_temp_pdf(ctx):
    assert all(not c[1].exists() for c in _split_calls(ctx))
    assert [p.name for p in ctx['docs'].iterdir()] == ["acme_w2.pdf"]


@then(parsers.parse('nothing from "{name}" is summed'))
def nothing_summed(ctx, name):
    for row in ctx['rows']:
        assert not any(src.startswith(name) for src, _f, _v in row.contributions)


@given(parsers.parse('"{name}" also has a Form 1099-INT page'))
def add_other_page(ctx, name):
    # names the form without its title, so the combined-file guard (Contract 07) leaves the file to the split
    ctx['split_spec'].append(["Copy of Form 1099-INT for your records", "Payer's name KLMN Synthetic Bank"])
    _pages_pdf(ctx['docs'] / name, ctx['split_spec'])


@given(parsers.parse('"{name}" also has a W-2 instructions page'))
def add_instructions_page(ctx, name):
    ctx['split_spec'].append(["Notice to Employee", "Do you have to file? Refer to the Form 1040 instructions.",
                              "Instructions for Employee (continued from back of Copy C)",
                              "Box 1. Enter this amount on the wages line of your tax return. Form W-2"])
    _pages_pdf(ctx['docs'] / name, ctx['split_spec'])


@then(parsers.parse('the report lists "{name}" as "{reason}"'))
def report_lists(ctx, name, reason):
    html = (ctx['out'] / "review_report.html").read_text(encoding="utf-8")
    assert f"<td>{name}</td><td>local</td><td>page read</td><td>{reason}</td>" in html


@then(parsers.parse('no extraction is called for "{name}"'))
def no_extraction(ctx, name):
    assert _local_calls(ctx, name) == []
    assert not [c for c in ctx['calls'] if c[0] == "api" and c[1].source_file == name]


@then(parsers.parse('"{name}" is extracted'))
def is_extracted(ctx, name):
    assert _local_calls(ctx, name) or [c for c in ctx['calls'] if c[0] == "api" and c[1].source_file == name]


@then(parsers.parse('the unread table lists "{name}" as "{reason}"'))
def unread_lists(ctx, name, reason):
    html = (ctx['out'] / "review_report.html").read_text(encoding="utf-8")
    start = html.index(_SECTIONS["unread table"])
    end = html.find("<h2", start + 1)
    section = html[start:end if end != -1 else len(html)]
    assert f"<td>{name}</td>" in section and f"<td>{reason}</td>" in section, section


@then(parsers.parse('every line row is "{text}"'))
def every_row_is(ctx, text):
    five = ("wages", "federal_withholding_w2", "tax_exempt_interest", "taxable_interest", "ordinary_dividends")
    notes = {r.category: r.note for r in ctx['rows']}
    assert all(notes.get(c) == text for c in five), notes


_SECTIONS = {"extraction trace": "Step 1 - Extraction trace", "unread table": "Unread documents",
             "redaction table": "Step 0 - Redaction"}


@then(parsers.parse('the {table} lists "{name}" as document {n:d}'))
def table_lists_number(ctx, table, name, n):
    html = (ctx['out'] / "review_report.html").read_text(encoding="utf-8")
    start = html.index(_SECTIONS[table])
    end = html.find("<h2", start + 1)
    section = html[start:end if end != -1 else len(html)]
    assert f"<td>{n}</td><td>{name}</td>" in section, section


@given(parsers.parse('the redaction of "{name}" counts "{label}" {n:d} times'))
def redaction_counts(ctx, name, label, n):
    ctx.setdefault('redaction', {}).setdefault(name, ({}, []))[0][label] = n


@given(parsers.parse('the redaction of "{name}" still finds "{entries}"'))
def redaction_leftovers(ctx, name, entries):
    ctx.setdefault('redaction', {}).setdefault(name, ({}, []))[1].extend(e.strip() for e in entries.split(","))


@given(parsers.parse('the redaction of "{name}" is {status}'))
def redaction_status(ctx, name, status):
    ctx.setdefault('redaction_status', {})[name] = status


@then(parsers.parse('the redaction table shows "{detail}" for "{name}"'))
def redaction_detail(ctx, detail, name):
    html = (ctx['out'] / "review_report.html").read_text(encoding="utf-8")
    start = html.index(_SECTIONS["redaction table"])
    section = html[start:html.find("<h2", start + 1)]
    row = next(r for r in section.split("<tr>") if f"<td>{name}</td>" in r)
    assert f"<td>{detail}</td>" in row, row


@then(parsers.parse('the report does not contain "{text}"'))
def report_lacks(ctx, text):
    assert text not in (ctx['out'] / "review_report.html").read_text(encoding="utf-8")

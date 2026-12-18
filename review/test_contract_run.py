#!/usr/bin/env python3
"""
The run.py Contract (features/run/*.feature) run as tests with pytest-bdd.

run.py is called with small synthetic text PDFs (fitz). The redactor, the extractors, the eligibility
gate and the Drake lines are fakes that record their calls. All names are invented (ACME, KLMN).

Usage (WSL, from review/):
  .venv/bin/python -m pytest test_contract_run.py
"""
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


def _pdf(path, lines):
    doc = fitz.open()
    page = doc.new_page()
    for i, line in enumerate(lines):
        page.insert_text((72, 100 + i * 20), line, fontsize=11)
    doc.save(path)
    doc.close()


def _result(name, mode):
    return extract.ExtractionResult(form_type=extract.guess_form_type(name) or "unknown", source_file=name,
                                    extraction_mode=mode, extraction_time_ms=1, fields={})


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    c = {'tmp': tmp_path, 'docs': tmp_path / "docs", 'out': tmp_path / "out", 'calls': [],
         'stdout': "", 'exit': None}
    c['docs'].mkdir()
    monkeypatch.setattr(compare, 'extract_drake_lines', lambda _path: {})
    return c


# ── Given ────────────────────────────────────────────────────────────────────────

@given(parsers.parse('the documents "{names}"'))
def documents(ctx, names):
    for name in [n.strip() for n in names.split(",")]:
        _pdf(ctx['docs'] / name, ["ACME synthetic document"])


# ── When ─────────────────────────────────────────────────────────────────────────

def _run(ctx, monkeypatch, capsys, mode, names_ssns=True):
    import anthropic
    import run
    calls = ctx['calls']

    def fake_redact(src, out, names, ssns):
        calls.append(("redact",))
        Path(out).mkdir(parents=True, exist_ok=True)
        return [redact.RedactionResult(p.name, Path(out) / p.name, "OK") for p in sorted(Path(src).glob("*.pdf"))]

    def fake_local(pdf, *a, **k):
        calls.append(("local", Path(pdf)))
        return _result(Path(pdf).name, "local")

    def fake_api(redaction, client, *a, **k):
        calls.append(("api", redaction))
        return _result(redaction.source_file, "api")

    monkeypatch.setattr(eligibility, 'screen', lambda paths: [(Path(p), None) for p in paths])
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
    try:
        run.main()
    except SystemExit as e:
        ctx['exit'] = e.code
    ctx['stdout'] = capsys.readouterr().out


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

"""Entry point for the tax document review pipeline.

    python run.py --docs ./client_docs --drake ./return.pdf --mode api
    python run.py --docs ./client_docs --drake ./return.pdf --mode local
    python run.py --docs ./client_docs --drake ./return.pdf --mode both

Pipeline: redact (Step 0, api/both only) -> extract (Step 1, Claude API and/or local
Ollama) -> compare to the Drake return (Step 2) -> write one HTML report
(Step 3). No document that fails to produce an extraction is ever dropped
silently - it's recorded under "Unread documents" in the report.
"""
import importlib
import json
import sys
import time
from pathlib import Path

_REQUIRED = [
    ("anthropic", "anthropic"),
    ("fitz", "pymupdf"),
    ("pdfplumber", "pdfplumber"),
    ("PIL", "pillow"),
    ("requests", "requests"),
]


def _can_import(module_name: str) -> bool:
    try:
        importlib.import_module(module_name)
        return True
    except ImportError:
        return False


def check_dependencies():
    missing = [pip_name for mod_name, pip_name in _REQUIRED if not _can_import(mod_name)]
    if missing:
        print("Missing required packages. Install them with:")
        print(f"  pip install {' '.join(missing)}")
        sys.exit(1)


def _to_list(csv: str) -> list:
    return [x.strip() for x in csv.split(",") if x.strip()]


def _write_extraction_json(dir_path: Path, result) -> None:
    dir_path.mkdir(parents=True, exist_ok=True)
    out = dir_path / f"{Path(result.source_file).stem}.json"
    out.write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")


def _parse_args():
    import argparse

    ap = argparse.ArgumentParser(description="Tax document review pipeline - Claude API vs. local vision A/B test")
    ap.add_argument("--docs", required=True, help="Folder of source tax documents (PDFs)")
    ap.add_argument("--drake", required=True, help="Path to the Drake return PDF")
    ap.add_argument("--mode", choices=["api", "local", "both"], required=True)
    ap.add_argument("--output", default=None, help="Output folder (default: review/review_runs/<timestamp>)")
    ap.add_argument("--names", default="", help='Comma-separated taxpayer names to redact, e.g. "John Smith"')
    ap.add_argument("--ssns", default="", help='Comma-separated known SSNs to redact, e.g. "123-45-6789"')
    ap.add_argument("--api-model", default=None, help="Claude model for Path A (default: claude-sonnet-4-6)")
    ap.add_argument("--api-key", default=None, help="Anthropic API key (default: resolved from environment)")
    ap.add_argument("--ollama-url", default=None, help="Ollama base URL (default: http://localhost:11434)")
    ap.add_argument("--local-model", default=None, help="Exact Ollama model name for Path B (default: auto-detect an installed LFM2.5 Vision model)")
    return ap.parse_args()



def _not_extracted(unread: list, mode: str) -> list:
    """Documents this mode could not extract at all, as compare's skipped entries (Contract compare/02):
    a file that cannot be opened is UNREAD, one the redaction gate kept from the API is blocked, any other
    whole-document error is failed. The reason is fixed
    text, never the exception (it may name the file or a value). Gate and W-2 guard skips and single unread pages are not here."""
    import extract
    out, seen = [], set()
    for u in unread:
        if u["mode"] != mode or u["step"] in ("eligibility gate", "combined-file guard", "W-2 guard", "W-2 split", "page read") \
                or u["source_file"] in seen:
            continue
        seen.add(u["source_file"])
        if u["step"] == "file open":
            status, reason = "UNREAD", "file cannot be opened"
        elif u["step"] == "redaction gate":  # fixed text "blocked: redaction <status> (not sent to API)", run Contract 09
            status, reason = u["reason"].split(": ", 1)
        else:
            status, reason = "failed", "extraction error"
        out.append({"source_file": u["source_file"], "status": status, "reason": reason,
                    "form": extract.guess_form_type(u["source_file"])})
    return out

def _extract_split(pdf, groups, ollama_url, model, json_dir):
    """Item 2b (run Contract 04), local mode only: each EIN's pages go to their own temporary PDF and
    are extracted with the unchanged extractor (it dedups copy pages within each). Returns
    (results, failure, state, others, instructions). Pages in no EIN group are not read: instructions =
    1-based numbers of the W-2 instruction pages among them (listed only); others = the rest (run.py
    lists them and makes every line INCOMPLETE). Results are labelled "<file> (employer k of n)", no EIN. If any group
    fails, is UNREAD, or has a rejected or not-returned summed box, failure is one skipped entry for
    the whole file and results is empty: nothing from the file is summed (decision 5)."""
    import tempfile
    import fitz
    import compare
    import extract
    import w2_guard
    n, results, failure, states = len(groups), [], None, []
    with tempfile.TemporaryDirectory() as tmp, fitz.open(pdf) as src:
        for k, pages in enumerate(groups, 1):
            label = f"employer {k} of {n}"
            part = Path(tmp) / f"{pdf.stem}_employer_{k}.pdf"
            with fitz.open() as new:
                for p in pages:
                    new.insert_pdf(src, from_page=p, to_page=p)
                new.save(part)
            try:
                result = extract.extract_local(part, ollama_url=ollama_url, model=model, form_hint="W-2")
            except Exception:
                failure, states = ("failed", f"{label}: extraction error"), states + ["failed"]
                break
            state = _progress_state(result)
            states.append(state)
            rejected = [f for f in result.verification_failures if compare.categorize_field(f)]
            missing = [f for f in result.not_returned if compare.categorize_field(f)]
            if state == "UNREAD":
                failure = ("UNREAD", f"{label}: no page read")
            elif rejected:
                failure = ("rejected", f"{label}: {rejected[0]}")
            elif missing:
                failure = ("failed", f"{label}: {missing[0]} not returned")
            if failure:
                break
            result.source_file = f"{pdf.name} ({label})"
            results.append(result)
        grouped = {p for pages in groups for p in pages}
        ungrouped = [p for p in range(src.page_count) if p not in grouped]
    known = w2_guard.instruction_pages(pdf, ungrouped) if ungrouped else set()
    instructions = [p + 1 for p in ungrouped if p in known]
    others = [p + 1 for p in ungrouped if p not in known]
    if others and "read" in states:
        states.append("partial")
    for state in ("failed", "UNREAD", "partial", "read"):
        if state in states:
            break
    if failure:
        return [], {"source_file": pdf.name, "status": failure[0], "reason": failure[1],
                    "form": "W-2", "step": "W-2 split"}, state, others, instructions
    for result in results:
        _write_extraction_json(json_dir, result)
    return results, None, state, others, instructions


def _progress_state(result):
    """read | partial | UNREAD for a document that came back (run Contract 02)."""
    if result.unread_pages and "text" not in result.page_routes:
        return "UNREAD"
    return "partial" if result.status == "partial" else "read"


def _progress(i, n, seconds, state):
    """One stderr line per document: no file name, no value (run Contract 02)."""
    print(f"doc {i}/{n} done, {seconds:.1f}s, {state}", file=sys.stderr, flush=True)


def main():
    check_dependencies()
    # Import review's own modules only after dependencies are confirmed present -
    # they import fitz/pdfplumber/requests/anthropic at module level.
    import redact
    import extract
    import compare
    import report
    import eligibility
    import form_titles
    import w2_guard

    args = _parse_args()
    api_model = args.api_model or extract.DEFAULT_API_MODEL
    ollama_url = args.ollama_url or extract.DEFAULT_OLLAMA_URL

    docs_dir = Path(args.docs).resolve()
    drake_path = Path(args.drake).resolve()
    if not docs_dir.is_dir():
        sys.exit(f"--docs folder not found: {docs_dir}")
    if not drake_path.is_file():
        sys.exit(f"--drake file not found: {drake_path}")

    source_pdfs = sorted(p for p in docs_dir.iterdir() if p.suffix.lower() == ".pdf")
    numbers = {p.name: i for i, p in enumerate(source_pdfs, 1)}  # position in --docs, used everywhere (Contract 05)
    if not source_pdfs:
        sys.exit(f"No PDFs found in {docs_dir}")

    # Same eligibility gate as check4_run.py: a skipped document is never
    # extracted, and every 1040 line it feeds is INCOMPLETE, never FLAG.
    screen_results = eligibility.screen(source_pdfs)
    skipped = [{"source_file": p.name, "reason": r} for p, r in screen_results if r]
    eligible_pdfs = [p for p, r in screen_results if not r]
    if skipped:
        print(f"Eligibility: {len(skipped)} of {len(source_pdfs)} document(s) skipped (not extracted)")
    # Combined-file guard (fix 4, run Contract 07): a file whose pages carry more than one form title
    # (W-2 + 1099-INT, ...) is not extracted, in every mode; no form is known, so all five lines are INCOMPLETE.
    combined = [p for p in eligible_pdfs if form_titles.combined(p)]
    skipped += [{"source_file": p.name, "reason": form_titles.COMBINED, "step": "combined-file guard"} for p in combined]
    eligible_pdfs = [p for p in eligible_pdfs if p not in combined]
    # W-2 guard (item 2a): reads the ORIGINAL file here, in every mode, before copy-page dedup.
    # A file whose W-2 pages are not all copies of one W-2 is not extracted; it feeds the W-2 lines.
    # Item 2b: a file whose W-2 pages show different EINs (each EIN's pages all copies of one W-2)
    # is split by EIN in local mode; in API mode it stays not handled (decision 4).
    plans = [(p, w2_guard.plan(p)) for p in eligible_pdfs]
    skipped += [{"source_file": p.name, "reason": w2_guard.NOT_HANDLED, "form": "W-2", "step": "W-2 guard"}
                for p, plan in plans if plan is not None]
    eligible_pdfs = [p for p, plan in plans if plan is None]
    splits = {p.name: plan for p, plan in plans if isinstance(plan, list)}
    skipped_names = {s["source_file"] for s in skipped}
    local_skipped = [s for s in skipped if s["source_file"] not in splits]

    out_dir = Path(args.output).resolve() if args.output else (
        Path(__file__).resolve().parent / "review_runs" / time.strftime("%Y%m%d_%H%M%S")
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    redacted_dir = out_dir / "redacted"
    extractions_dir = out_dir / "extractions"

    # Step 0 redaction exists only for what is sent to the API: local mode reads the
    # originals on this machine and skips it entirely (run Contract 01).
    redaction_results = []
    if args.mode != "local":
        print(f"Step 0: redacting {len(source_pdfs)} document(s) -> {redacted_dir}")
        try:
            redaction_results = redact.redact_folder(docs_dir, redacted_dir, _to_list(args.names), _to_list(args.ssns))
        except ValueError as e:
            sys.exit(str(e))
        for r in redaction_results:
            print(f"  {r.status:<6} {r.source_file}")
    redaction_by_file = {r.source_file: r for r in redaction_results}

    modes = ["api", "local"] if args.mode == "both" else [args.mode]
    extractions_by_mode = {}
    unread = []
    local_model = None
    for mode in modes:
        for s in skipped:
            if mode == "local" and s["source_file"] in splits:
                continue
            if s.get("step") in ("W-2 guard", "combined-file guard"):
                unread.append({"source_file": s["source_file"], "mode": mode, "step": s["step"],
                               "reason": s["reason"]})
            else:
                unread.append({"source_file": s["source_file"], "mode": mode, "step": "eligibility gate",
                               "reason": f"ineligible: {s['reason']}"})

    if "api" in modes:
        print(f"Step 1: extracting via Claude API ({api_model})")
        import anthropic

        client = anthropic.Anthropic(api_key=args.api_key) if args.api_key else anthropic.Anthropic()
        results, auth_failed = [], False
        for i, pdf in enumerate(source_pdfs, 1):
            started, state = time.monotonic(), "failed"
            if pdf.name in skipped_names:
                _progress(i, len(source_pdfs), 0.0, "skipped")
                continue
            redaction = redaction_by_file.get(pdf.name)
            if auth_failed:
                unread.append({"source_file": pdf.name, "mode": "api", "step": "extraction",
                                "reason": "skipped after earlier auth/connection failure"})
            elif redaction is None:
                unread.append({"source_file": pdf.name, "mode": "api", "step": "redaction",
                                "reason": "no redaction result (unexpected)"})
            else:
                form_hint = extract.guess_form_type(pdf.name)
                try:
                    result = extract.extract_api(redaction, client, model=api_model, form_hint=form_hint)
                    results.append(result)
                    _write_extraction_json(extractions_dir / "api", result)
                    state = _progress_state(result)
                    print(f"  {result.status.upper():<9} {pdf.name} ({result.extraction_time_ms} ms)")
                except extract.RedactionGateError:
                    # fixed text, never the exception (it names the file)
                    reason = f"blocked: redaction {redaction.status} (not sent to API)"
                    unread.append({"source_file": pdf.name, "mode": "api", "step": "redaction gate", "reason": reason})
                    print(f"  BLOCKED {pdf.name}: {reason}")
                except extract.UnreadableDocument as e:
                    # §3.1 - a first-class output category, not lumped in with a
                    # model/network extraction failure.
                    state = "UNREAD"
                    unread.append({"source_file": pdf.name, "mode": "api", "step": "file open", "reason": str(e)})
                    print(f"  UNREADABLE {pdf.name}: {e}")
                except (anthropic.AuthenticationError, anthropic.APIConnectionError) as e:
                    auth_failed = True
                    unread.append({"source_file": pdf.name, "mode": "api", "step": "extraction",
                                    "reason": f"{type(e).__name__}: {e}"})
                    print(f"  FAIL   {pdf.name}: {e} - aborting remaining API calls")
                except Exception as e:
                    unread.append({"source_file": pdf.name, "mode": "api", "step": "extraction",
                                    "reason": f"{type(e).__name__}: {e}"})
                    print(f"  FAIL   {pdf.name}: {e}")
            _progress(i, len(source_pdfs), time.monotonic() - started, state)
        extractions_by_mode["api"] = results

    if "local" in modes:
        print(f"Step 1: extracting via local Ollama ({ollama_url})")
        results = []
        try:
            local_model = extract.resolve_local_vision_model(ollama_url, override=args.local_model)
            print(f"  using local model: {local_model}")
        except RuntimeError as e:
            print(f"  {e}")
            for pdf in eligible_pdfs:
                unread.append({"source_file": pdf.name, "mode": "local", "step": "model resolution", "reason": str(e)})
        for i, pdf in enumerate(source_pdfs, 1):
            started, state = time.monotonic(), "failed"
            if pdf.name in splits:
                if local_model:
                    split_results, failure, state, others, instructions = _extract_split(pdf, splits[pdf.name], ollama_url,
                                                                   local_model, extractions_dir / "local")
                    results += split_results
                    numbers.update({r.source_file: i for r in split_results})  # each employer keeps the file's number
                    if failure:
                        local_skipped.append(failure)
                        unread.append({"source_file": pdf.name, "mode": "local", "step": "W-2 split",
                                       "reason": f"{failure['status']}: {failure['reason']}"})
                    for p in instructions:
                        # W-2 instructions feed no line: listed only, no line INCOMPLETE
                        unread.append({"source_file": pdf.name, "mode": "local", "step": "page read",
                                       "reason": f"page {p}: W-2 instructions, not read"})
                    for p in others:
                        # no form: a page outside every EIN group could feed any line (all five INCOMPLETE)
                        local_skipped.append({"source_file": pdf.name, "status": "UNREAD",
                                              "reason": f"page {p} not read: not a W-2 page in a split file"})
                        unread.append({"source_file": pdf.name, "mode": "local", "step": "page read",
                                       "reason": f"UNREAD page {p}: not a W-2 page, not read in a split file"})
                    print(f"  SPLIT    {pdf.name}: {len(splits[pdf.name])} employer(s), "
                          f"{'not summed' if failure else 'summed'}")
                _progress(i, len(source_pdfs), time.monotonic() - started, state)
                continue
            if pdf.name in skipped_names:
                _progress(i, len(source_pdfs), 0.0, "skipped")
                continue
            if local_model:
                form_hint = extract.guess_form_type(pdf.name)
                try:
                    result = extract.extract_local(pdf, ollama_url=ollama_url, model=local_model, form_hint=form_hint)
                    results.append(result)
                    _write_extraction_json(extractions_dir / "local", result)
                    state = _progress_state(result)
                    print(f"  {result.status.upper():<9} {pdf.name} ({result.extraction_time_ms} ms)")
                    for u in result.unread_pages:
                        unread.append({"source_file": pdf.name, "mode": "local", "step": "page read",
                                       "reason": f"UNREAD page {u['page']}: {u['reason']}"})
                except extract.UnreadableDocument as e:
                    state = "UNREAD"
                    unread.append({"source_file": pdf.name, "mode": "local", "step": "file open", "reason": str(e)})
                    print(f"  UNREADABLE {pdf.name}: {e}")
                except Exception as e:
                    unread.append({"source_file": pdf.name, "mode": "local", "step": "extraction",
                                    "reason": f"{type(e).__name__}: {e}"})
                    print(f"  FAIL   {pdf.name}: {e}")
            _progress(i, len(source_pdfs), time.monotonic() - started, state)
        extractions_by_mode["local"] = results

    print("Step 2: comparing to Drake return")
    comparisons_by_mode = {}
    for mode in modes:
        results, not_counted = extractions_by_mode.get(mode, []), _not_extracted(unread, mode)
        mode_skipped = local_skipped if mode == "local" else skipped
        if results or mode_skipped or not_counted:
            comparisons_by_mode[mode] = compare.compare(results, drake_path, skipped=mode_skipped + not_counted,
                                                        numbers=numbers)

    ab_rows = None
    if args.mode == "both":
        ab_rows = report.compute_ab_summary(extractions_by_mode.get("api", []), extractions_by_mode.get("local", []), unread)

    run_meta = {
        "docs folder": docs_dir,
        "drake return": drake_path,
        "mode": args.mode,
        "generated at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "api model": api_model if "api" in modes else "-",
        "local model": local_model if "local" in modes and local_model else "-",
    }
    report_path = out_dir / "review_report.html"
    print("Step 3: writing report")
    report.build_report(run_meta=run_meta, redaction_results=redaction_results,
                         extractions_by_mode=extractions_by_mode, unread=unread,
                         comparisons_by_mode=comparisons_by_mode, ab_rows=ab_rows,
                         out_path=report_path, doc_numbers=numbers)

    print(f"\nDone. Report: {report_path}")
    if unread:
        print(f"WARNING: {len(unread)} document(s) unread - see report for details.")

    total_extracted = sum(len(results) for results in extractions_by_mode.values())
    if total_extracted == 0:
        sys.exit(
            f"ERROR: 0 documents extracted across {len(modes)} mode(s) run "
            f"({', '.join(modes)}) - the report was written but is empty of "
            "results. Aborting with a non-zero exit so a batch/overnight run "
            "doesn't look clean when it wasn't."
        )


if __name__ == "__main__":
    main()

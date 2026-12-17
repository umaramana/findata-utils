"""
Check Extractor — check pages from bank statement PDFs into an editable table,
then export to Excel/CSV. 100% local: check no. and amount from the PDF text,
Tesseract finds the payee label, Surya (CPU) reads only the payee strip.
Core logic lives in bookkeeping/check_extractor.py.
"""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bookkeeping"))
import check_extractor as ce  # noqa: E402
import payee_match as pm  # noqa: E402

SS = st.session_state


@st.cache_resource(show_spinner="Loading the payee reader (first run downloads ~1-2 GB)...")
def _get_engine():
    return ce.SuryaEngine()


def _file_key(files):
    return tuple((f.name, f.size) for f in files)


# ── Step 1: Upload ────────────────────────────────────────────────────────────

def _render_upload():
    st.subheader("Step 1: Upload Check Pages")
    files = st.file_uploader("Check pages from bank statement PDFs", type=ce.SUPPORTED_TYPES,
                             accept_multiple_files=True,
                             help="Pages without PDF text (scans, photos) are flagged, not read.")
    lookups = st.file_uploader("Payee lookup (optional)", type=["csv", "xlsx"], accept_multiple_files=True,
                               key="ck_lookups",
                               help="The contractor lookup from the Statement Extractor and/or a Tagger lookup. "
                                    "Only COGS and Independent Contractor rows are used as payees. "
                                    "Nothing uploaded = payee left blank and flagged 'type payee'.")
    SS.ck_lookup_files = [(f.name, f.getvalue()) for f in (lookups or [])]
    if not files:
        return None

    if SS.get("ck_pages_key") != _file_key(files):
        pages = []
        for f in files:
            try:
                pages += [(f.name,) + tuple(p) for p in ce.load_pages(f.name, f.getvalue())]
            except Exception as e:
                st.error(f"{f.name}: could not read file ({e})")
        SS.ck_pages, SS.ck_pages_key = pages, _file_key(files)

    pages = SS.ck_pages
    st.caption(f"{len(pages)} page(s) from {len(files)} file(s)")
    cols = st.columns(6)
    for i, (name, n, img, _words) in enumerate(pages[:24]):
        cols[i % 6].image(img, caption=f"{name} p{n}", width='stretch')
    if len(pages) > 24:
        st.caption(f"... and {len(pages) - 24} more")
    return pages


def _run_extraction(pages):
    try:
        engine = _get_engine()
    except ce.OcrEngineError as e:
        st.error(str(e))
        return

    results, total = [], {"pages": 0, "checks": 0, "strips": 0, "seconds": 0.0}
    bar = st.progress(0.0, text="Extracting...")
    for p, page in enumerate(pages, start=1):
        name, n = page[0], page[1]
        bar.progress((p - 1) / len(pages), text=f"Page {p} of {len(pages)}: {name} p{n}")
        try:
            got, summary = ce.extract_all([page], label_finder=ce.tesseract_label_finder,
                                          reader=engine.read_strips)
        except ce.OcrEngineError as e:
            bar.empty()
            st.error(str(e))
            return
        except Exception as e:  # one bad page shouldn't stop the batch
            st.warning(f"{name} p{n}: extraction error ({e})")
            continue
        results += got
        for k in total:
            total[k] += summary[k]
    bar.empty()

    SS.ck_checks = [chk for chk, _ in results]
    SS.ck_raw = [f["raw_text"] for _, f in results]
    SS.ck_fields = [(f, False) for _, f in results]
    SS.ck_summary = ce.run_summary_text(dict(total, seconds=round(total["seconds"], 1)))
    SS.ck_df_key = SS.ck_pages_key
    SS.ck_run = SS.get("ck_run", 0) + 1  # fresh editor state per extraction
    SS.ck_rows_key = None
    st.success(f"Extracted {len(results)} check(s).")


def _build_rows():
    """Rows from the stored OCR fields, matched to the uploaded lookups. Re-run on upload change, no re-OCR."""
    uploads = SS.get("ck_lookup_files", [])
    key = (SS.ck_run, tuple((n, len(b)) for n, b in uploads))
    if SS.get("ck_rows_key") == key:
        return
    matcher = pm.load_matcher_from_uploads(uploads) if uploads else None
    rows = []
    for chk, (fields, failed) in zip(SS.ck_checks, SS.ck_fields):
        fields = dict(fields)
        if matcher and not failed:
            ce.apply_payee_match(fields, matcher)
        rows.append(ce.build_row(chk, fields, ocr_failed=failed))
    SS.ck_df = pd.DataFrame(rows)
    SS.ck_rows_key = key
    SS.ck_editor_v = SS.get("ck_editor_v", 0) + 1  # fresh editor state for the new rows


# ── Step 2: Review ────────────────────────────────────────────────────────────

def _render_review():
    st.subheader("Step 2: Review")
    if SS.get("ck_summary"):
        st.caption(SS.ck_summary)
    df = SS.ck_df
    edited = st.data_editor(
        df, key=f"ck_editor_{SS.ck_editor_v}", hide_index=True, width='stretch',
        disabled=["Source", "Page", "Check #", "Payee (OCR)"],
        column_config={
            "Check No.": st.column_config.TextColumn(),
            "Amount": st.column_config.NumberColumn(format="$%.2f"),
            "Payee": st.column_config.TextColumn(width="medium"),
            "Payee (OCR)": st.column_config.TextColumn(width="medium", help="Payee as read, before matching."),
            "Confidence": st.column_config.SelectboxColumn(options=ce.CONF_LEVELS, required=True),
            "Flag": st.column_config.TextColumn(width="medium", help="Why the row needs a look; blank = none."),
        },
    )

    labels = [f"{i + 1}. {r['Source']} p{r['Page']} #{r['Check #']} — {r['Payee'] or '(no payee)'}"
              for i, r in edited.iterrows()]
    pick = st.selectbox("View check", range(len(labels)), format_func=lambda i: labels[i])
    left, right = st.columns([3, 2])
    left.image(SS.ck_checks[pick].image, width='stretch')
    with right:
        row = edited.iloc[pick]
        st.markdown(f"**Confidence:** {row['Confidence']}  \n**Flag:** {row['Flag'] or 'none'}")
        with st.expander("Text read (printed line and payee strip)"):
            st.code(SS.ck_raw[pick] or "(no text)", language=None)
    return edited


def _render_sidebar_counts(df):
    counts = df["Confidence"].value_counts()
    st.sidebar.markdown("**Check Confidence**")
    c1, c2, c3 = st.sidebar.columns(3)
    c1.metric("HIGH", int(counts.get("HIGH", 0)))
    c2.metric("MED", int(counts.get("MEDIUM", 0)))
    c3.metric("LOW", int(counts.get("LOW", 0)))
    st.sidebar.caption(f"{int((df['Flag'].fillna('').astype(str).str.strip() != '').sum())} flagged")


# ── Step 3: Export ────────────────────────────────────────────────────────────

def _render_export(df):
    st.subheader("Step 3: Export")
    c1, c2, _ = st.columns([1, 1, 3])
    c1.download_button("Download Excel", ce.to_excel(df), file_name="checks.xlsx", type="primary",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    c2.download_button("Download CSV", df[[c for c in ce.EXPORT_COLS if c in df.columns]].to_csv(index=False).encode(),
                       file_name="checks.csv", mime="text/csv")


# ── Page ──────────────────────────────────────────────────────────────────────

st.title("Check Extractor")
st.info("🔒 All processing runs locally. No data sent to any external service. "
        "Payee lookups are read from your upload only; nothing is saved.")
st.markdown("---")

pages = _render_upload()
if pages and st.button("Extract All", type="primary"):
    _run_extraction(pages)

if pages and SS.get("ck_df_key") == SS.get("ck_pages_key"):
    st.markdown("---")
    _build_rows()
    edited = _render_review()
    _render_sidebar_counts(edited)
    st.markdown("---")
    _render_export(edited)

"""
Bank Statements — extract transactions from statement PDFs/images, fill check payees
from a Check Extractor register, review totals, download Summary -> Master -> months.
"""
import os
import tempfile
from datetime import date

import pandas as pd
import streamlit as st

import bank_statements as B
import contractor_lookup as CL
from pdf_text import file_pages
from check_register import load_register


def _save_temp(uploaded):
    suffix = os.path.splitext(uploaded.name)[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
        f.write(uploaded.getvalue())
        return f.name


def _totals_table(totals):
    for name, (printed, extracted, ok) in totals.items():
        if ok is None:
            st.markdown(f"⚪ **{name}**: extracted {extracted:,.2f} (no printed total)")
        elif ok:
            st.markdown(f":green[✅ **{name}**: {printed:,.2f} = {extracted:,.2f}]")
        else:
            st.markdown(f":red[❌ **{name}**: printed {printed:,.2f}, extracted {extracted:,.2f}, "
                        f"gap {extracted - printed:+,.2f}]")


st.title("Statement Extractor")
st.markdown("---")

fmt = st.selectbox("Statement format", list(B.FORMATS))
files = st.file_uploader("Upload statements (PDF or image; CSV for a Wave export)",
                         type=["pdf", "png", "jpg", "jpeg", "csv"],
                         accept_multiple_files=True, key="bank_stmts")
reg_file = st.file_uploader("Check register (optional, Check Extractor Excel)", type=["xlsx"], key="bank_reg")

if files and st.button("Extract", type="primary"):
    register = None
    if reg_file is not None:
        try:
            register = load_register(reg_file)
        except Exception as e:
            st.error(f"Register: {e}")
            st.stop()
    results = []
    for up in files:
        path = _save_temp(up)
        try:
            if up.name.lower().endswith('.csv'):
                pages, how = [up.getvalue().decode('utf-8-sig', errors='replace')], 'CSV'
            else:
                with st.spinner(f"Reading {up.name}..."):
                    pages, how = file_pages(path)
            parsed = B.parse_file(fmt, pages)
            B.apply_register(parsed['transactions'], register)
            results.append({'name': up.name, 'how': how, **parsed})
        except Exception as e:
            st.error(f"{up.name}: {e}")
        finally:
            os.unlink(path)
    st.session_state['bank_results'] = results

results = st.session_state.get('bank_results')
if results:
    for r in results:
        with st.expander(f"{r['name']} — {len(r['transactions'])} rows (read as {r['how']})", expanded=True):
            _totals_table(r['totals'])
            if r['unparsed']:
                st.warning(f"{len(r['unparsed'])} line(s) had no amount and were not added:")
                st.code("\n".join(r['unparsed']))
            st.dataframe(pd.DataFrame(
                [{'date': t['date'], 'description': t['description'], 'amount': t['amount'],
                  'section': t['section'], 'status': t['status'], 'filename': r['name']} for t in r['transactions']]),
                width='stretch', hide_index=True)
    if not any(r['transactions'] for r in results):
        st.error("No rows were extracted from any file, so there is nothing to download. "
                 "Check the statement format selected above.")
        st.stop()
    st.download_button(
        "Download Excel", data=B.build_workbook(results), file_name="bank_statements.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")

    st.markdown("---")
    st.subheader("Contractor lookup")
    st.caption("Zelle payments and checks with a payee from the register (money out only). "
               "Delete anyone who is not a contractor (family, personal Zelle) and fix names before "
               "downloading; give two rows the same name to merge them. "
               "1099-NEC threshold: $600 for 2025 payments, $2,000 for 2026.")
    contractors = CL.build_contractor_table([t for r in results for t in r['transactions']])
    if not contractors:
        st.info("No Zelle payments or register-filled checks found.")
    else:
        edited = st.data_editor(
            pd.DataFrame(contractors), num_rows="dynamic", hide_index=True, width='stretch',
            disabled=['payments', 'total', 'rails', CL.DUP_COL], key="contractor_table",
            column_config={'total': st.column_config.NumberColumn(format="%.2f")})
        client_id = st.text_input("Client ID (for the file name)", key="contractor_client_id").strip()
        lookup = pd.DataFrame(CL.lookup_rows(edited.to_dict('records'), date.today().isoformat()),
                              columns=CL.LOOKUP_COLS)
        st.download_button(
            "Download lookup", data=lookup.to_csv(index=False).encode('utf-8'),
            file_name=f"{client_id or 'client'}_lookup.csv", mime="text/csv", disabled=lookup.empty)

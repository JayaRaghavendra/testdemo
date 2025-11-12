import io
import os
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from src.graph.app import build_graph
from src.validator.router import has_llm

st.set_page_config(page_title="SOP Validator", layout="wide")
st.title("SOP Checklist Validator")

load_dotenv(override=True)

with st.sidebar:
    st.header("Upload Files")
    # Required SOP checklist; must include a column named 'checks'
    sop_file = st.file_uploader("SOP checklist (csv/xlsx)", type=["csv", "xlsx", "xls"], accept_multiple_files=False)
    # One or more input files (csv/xlsx). These can be any datasets
    input_files = st.file_uploader("Input files (csv/xlsx)", type=["csv", "xlsx", "xls"], accept_multiple_files=True)
    run_btn = st.button("Run Validation")

# Helpers to read uploaded files to DataFrames

def _read_df(upload):
    """Read an uploaded CSV/XLSX file into a DataFrame. For Excel, use the first sheet.
    Uses getvalue() when available to avoid consuming the upload stream multiple times.
    """
    if upload is None:
        return None
    name = upload.name.lower()
    data = upload.getvalue() if hasattr(upload, 'getvalue') else upload.read()
    bio = io.BytesIO(data)
    if name.endswith(".csv"):
        # Try utf-8 then fallback to latin1
        try:
            return pd.read_csv(io.BytesIO(data))
        except Exception:
            return pd.read_csv(io.BytesIO(data), encoding="latin1")
    else:
        # Default: read first sheet
        return pd.read_excel(bio)


def _make_metadata(named_dfs):
    """Build a text block describing each uploaded dataset: name + columns."""
    lines = []
    for name, df in named_dfs:
        cols = ", ".join([str(c) for c in df.columns])
        lines.append(f"FILE: {name} | COLUMNS: {cols}")
    print("########## METADATA ##########", "\n".join(lines), "##############################")
    return "\n".join(lines)


results_df = None

# Preview section
if sop_file is not None:
    sop_preview = _read_df(sop_file)
    if sop_preview is not None:
        st.subheader("SOP Preview")
        st.dataframe(sop_preview.head(20), use_container_width=True)

if input_files:
    st.subheader("Input Files Preview")
    for upload in input_files:
        df = _read_df(upload)
        if df is not None:
            with st.expander(f"{upload.name}"):
                st.dataframe(df.head(20), use_container_width=True)

if run_btn:
    # Load SOP
    sop_df = _read_df(sop_file)
    if sop_df is None or "checks" not in sop_df.columns:
        st.error("SOP file must have a column named 'checks'.")
    else:
        # Load all input datasets
        named_dfs = []
        for upload in (input_files or []):
            df = _read_df(upload)
            if df is not None:
                named_dfs.append((upload.name, df))

        if not named_dfs:
            st.error("Please upload at least one input file (csv/xlsx).")
        else:
            datasets = {name: df for name, df in named_dfs}
            metadata_text = _make_metadata(named_dfs)
        
            print("metadata_text:", metadata_text)
            print("dataets", datasets)
            # Build graph (no stock/master/gr assumptions) and run each SOP check
            wf = build_graph(datasets=datasets, metadata_text=metadata_text)
            results = []
            for _, row in sop_df.iterrows():
                check_text = str(row.get("checks"))
                out = wf.invoke({"check": check_text})
                res = out.get("result", {})
                # propagate id/severity if present
                for extra in ("id", "severity"):
                    if extra in sop_df.columns:
                        res[extra] = row.get(extra)
                results.append(res)

            results_df = pd.DataFrame(results)
            st.subheader("Results")
            # st.dataframe(results_df.iloc[:, [0, 2]], use_container_width=True) #change
            st.dataframe(results_df, use_container_width=True) #change

            # Offer a downloadable Excel
            with io.BytesIO() as bio:
                with pd.ExcelWriter(bio, engine="openpyxl") as xw:
                    results_df.to_excel(xw, index=False, sheet_name="results")
                bio.seek(0)
                st.download_button(
                    label="Download results.xlsx",
                    data=bio.read(),
                    file_name="results.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )

status = "LLM routing: Active" if has_llm() else "LLM routing: Inactive (set .env: OPENAI_API_KEY/base_url/AZURE_API_VERSION/OPENAI_MODEL)"
st.caption(status)




from typing import Dict, Any, Optional, List
import pandas as pd

from src.validator.tools import (
    ToolResult,
    duplicates_check,
    match_master_on_keys,
    validate_email_format,
)

from src.validator.router import route_check

TOOLS = {
    "duplicates_check": duplicates_check,
    "match_master_on_keys": match_master_on_keys,
    "validate_email_format": validate_email_format,
}


def _auto_detect_master(datasets: Optional[Dict[str, pd.DataFrame]]) -> Optional[pd.DataFrame]:
    """Heuristic: treat any df with Material Code + Batch and no Current Stock as master."""
    if not datasets:
        return None
    for name, df in datasets.items():
        cols = set([str(c) for c in df.columns])
        if ("Material Code" in cols and "Batch" in cols) and ("Current Stock" not in cols and "Current_Stock" not in cols):
            return df
    return None


def _name_for_df(datasets: Optional[Dict[str, pd.DataFrame]], target: Optional[pd.DataFrame]) -> Optional[str]:
    if not datasets or target is None:
        return None
    for name, df in datasets.items():
        if df is target:
            return name
    return None


def _columns_str(df: Optional[pd.DataFrame]) -> str:
    return ", ".join([str(c) for c in (df.columns if df is not None else [])])



def _infer_keys(df: pd.DataFrame) -> Optional[List[str]]:
    """Infer join keys by column name tokens (no hard-coded names).
    Looks for one column containing token 'material' and one containing 'batch'/'lot'.
    """
    def _tokens(s: str) -> set[str]:
        s = str(s).lower()
        for ch in "-_/":
            s = s.replace(ch, " ")
        return set(t for t in s.split() if t)

    material_col = None
    batch_col = None
    for c in df.columns:
        toks = _tokens(c)
        if material_col is None and ("material" in toks or "item" in toks or "sku" in toks):
            material_col = str(c)
        if batch_col is None and ("batch" in toks or "lot" in toks):
            batch_col = str(c)
        if material_col and batch_col:
            break
    return [material_col, batch_col] if (material_col and batch_col) else None


def _infer_date_col(df: pd.DataFrame) -> Optional[str]:
    """Infer a manufacturing date column by tokens (no hard-coded names).
    Prefers columns containing both 'date' and ('manufact','mfg','production','prod'). Falls back to any column with 'date'.
    """
    def _tokens(s: str) -> set[str]:
        s = str(s).lower()
        for ch in "-_/":
            s = s.replace(ch, " ")
        return set(t for t in s.split() if t)

    best = None
    for c in df.columns:
        toks = _tokens(c)
        if "date" in toks and ("manufact" in toks or "mfg" in toks or "production" in toks or "prod" in toks):
            return str(c)
        if best is None and "date" in toks:
            best = str(c)
    return best


def _load_default_master() -> Optional[pd.DataFrame]:
    """Load db.csv from the current working directory if present."""
    try:
        return pd.read_csv("db.csv")
    except Exception:
        return None


def run_check(
    check_text: str,
    datasets: Optional[Dict[str, pd.DataFrame]] = None,
    metadata_text: Optional[str] = None,
    intent: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    # If graph did not provide intent, route here
    intent = intent or route_check(check_text, metadata=metadata_text)
    if not intent:
        return {"check": check_text, "tool": None, "check_status": "fail", "details": {"error": "no tool", "reason": "unable to route"}, "data_source": None, "db_source": None, "data_source_reason": "router failed to select a dataset", "db_source_reason": None}
    tool_name = intent.get("tool")
    args = intent.get("args", {})

    fn = TOOLS.get(tool_name)
    if tool_name == "none" or not fn:
        return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no data", "reason": "no data found related to the check"}, "data_source": None, "db_source": None, "data_source_reason": None, "db_source_reason": None}

    dataset_name = args.get("dataset_name")
    if not dataset_name:
        pass

    target_df: Optional[pd.DataFrame] = datasets.get(dataset_name) if datasets else None
    if target_df is None:
        pass

    auto_reason = None
    if not dataset_name:
        if tool_name == "duplicates_check":
            cols = args.get("columns") or []
            sel = _select_best_dataset_for_duplicates(datasets, cols)
            if sel:
                dataset_name, target_df, auto_reason = sel
            else:
                return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no data", "reason": "no suitable dataset found for required columns"}, "data_source": None, "db_source": None, "data_source_reason": None, "db_source_reason": None}
        elif tool_name == "match_master_on_keys":
            sel = _select_best_dataset_for_match(datasets, args.get("keys"), args.get("column"))
            if sel:
                dataset_name, target_df, inferred_keys, inferred_col, auto_reason = sel
                if not args.get("keys") and inferred_keys:
                    args["keys"] = inferred_keys
                if not args.get("column") and inferred_col:
                    args["column"] = inferred_col
            else:
                return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no data", "reason": "no suitable dataset found for match_master_on_keys"}, "data_source": None, "db_source": None, "data_source_reason": None, "db_source_reason": None}
    elif target_df is None:
        if tool_name == "duplicates_check":
            cols = args.get("columns") or []
            sel = _select_best_dataset_for_duplicates(datasets, cols)
            if sel:
                dataset_name, target_df, auto_reason = sel
            else:
                return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no data", "reason": f"dataset '{dataset_name}' not found"}, "data_source": dataset_name, "db_source": None, "data_source_reason": None, "db_source_reason": None}
        elif tool_name == "match_master_on_keys":
            sel = _select_best_dataset_for_match(datasets, args.get("keys"), args.get("column"))
            if sel:
                dataset_name, target_df, inferred_keys, inferred_col, auto_reason = sel
                if not args.get("keys") and inferred_keys:
                    args["keys"] = inferred_keys
                if not args.get("column") and inferred_col:
                    args["column"] = inferred_col
            else:
                return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no data", "reason": f"dataset '{dataset_name}' not found"}, "data_source": dataset_name, "db_source": None, "data_source_reason": None, "db_source_reason": None}

    data_source = dataset_name
    data_source_reason = (auto_reason or f"Selected by router; columns: {_columns_str(target_df)}")
    data_source = dataset_name
    db_source: Optional[str] = None
    data_source_reason = f"Selected by router; columns: {_columns_str(target_df)}"
    db_source_reason: Optional[str] = None

    try:
        if tool_name == "duplicates_check":
            cols = args.get("columns") or []
            # Validate required columns exist
            missing = [c for c in cols if c not in target_df.columns]
            if missing:
                return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no data", "reason": f"missing columns in {data_source}: {missing}"}, "data_source": data_source, "db_source": None, "data_source_reason": data_source_reason, "db_source_reason": None}
            res = duplicates_check(target_df, cols, args.get("allowed", False))  # type: ignore
        elif tool_name == "match_master_on_keys":
            # Prefer default master.xlsx if available; else try uploaded datasets; else heuristic
            master_df: Optional[pd.DataFrame] = None
            if datasets and ('db.csv' in datasets):
                master_df = datasets['db.csv']
                db_source = 'db.csv'
                db_source_reason = "default db.csv from uploads"
            else:
                dm = _load_default_master()
                if dm is not None:
                    master_df = dm
                    db_source = 'db.csv'
                    db_source_reason = "default db.csv loaded from disk"
                else:
                    master_df = _auto_detect_master(datasets)
                    db_source = _name_for_df(datasets, master_df)
                    db_source_reason = "auto-detected master by keys/columns" if master_df is not None else "auto-detect master failed"

            if master_df is None:
                return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no data", "reason": "master dataset missing"}, "data_source": data_source, "db_source": db_source, "data_source_reason": data_source_reason, "db_source_reason": db_source_reason}

            keys = args.get("keys") or []
            column = args.get("column")
            # Infer keys/column if not provided
            if not keys:
                keys = _infer_keys(target_df) or _infer_keys(master_df)
            if not keys:
                return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no data", "reason": "unable to infer keys (Material Code, Batch)"}, "data_source": data_source, "db_source": db_source, "data_source_reason": data_source_reason, "db_source_reason": db_source_reason}
            if not column:
                c_target = _infer_date_col(target_df)
                c_master = _infer_date_col(master_df)
                column = c_target if (c_target and c_master and c_target == c_master) else (c_target or c_master)
            if not column:
                return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no data", "reason": "unable to infer date column"}, "data_source": data_source, "db_source": db_source, "data_source_reason": data_source_reason, "db_source_reason": db_source_reason}
            # Validate keys/column presence on both datasets
            miss_target = [k for k in keys if k not in target_df.columns]
            miss_master = [k for k in keys if k not in master_df.columns]
            col_missing: List[str] = []
            if column and (column not in target_df.columns or column not in master_df.columns):
                col_missing = [column]
            if miss_target or miss_master or col_missing:
                reason = []
                if miss_target:
                    reason.append(f"missing keys in {data_source}: {miss_target}")
                if miss_master:
                    reason.append(f"missing keys in master: {miss_master}")
                if col_missing:
                    reason.append(f"missing column in datasets: {col_missing}")
                return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no data", "reason": "; ".join(reason)}, "data_source": data_source, "db_source": db_source, "data_source_reason": data_source_reason, "db_source_reason": db_source_reason}
            res = match_master_on_keys(target_df, master_df, keys, column)  # type: ignore
        else:
            return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": "no tool", "reason": "unsupported tool"}, "data_source": data_source, "db_source": db_source, "data_source_reason": data_source_reason, "db_source_reason": db_source_reason}
    except Exception as e:
        return {"check": check_text, "tool": tool_name, "check_status": "fail", "details": {"error": str(e), "args": args}, "data_source": data_source, "db_source": db_source, "data_source_reason": data_source_reason, "db_source_reason": db_source_reason}

    return {
        "check": check_text,
        "tool": tool_name,
        "check_status": "pass" if res.passed else "fail",
        "details": res.info,
        "data_source": data_source,
        "db_source": db_source,
        "data_source_reason": data_source_reason,
        "db_source_reason": db_source_reason,
    }





def _dataset_has_columns(df: pd.DataFrame, cols: List[str]) -> bool:
    if df is None:
        return False
    s = set(str(c) for c in df.columns)
    return all(c in s for c in cols)


def _select_best_dataset_for_duplicates(datasets: Optional[Dict[str, pd.DataFrame]], cols: List[str]) -> Optional[tuple[str, pd.DataFrame, str]]:
    if not datasets:
        return None
    for name, df in datasets.items():
        if _dataset_has_columns(df, cols):
            reason = f"auto-selected dataset '{name}' because it contains required columns {cols}"
            return name, df, reason
    return None


def _select_best_dataset_for_match(datasets: Optional[Dict[str, pd.DataFrame]], keys: Optional[List[str]], column: Optional[str]) -> Optional[tuple[str, pd.DataFrame, Optional[List[str]], Optional[str], str]]:
    if not datasets:
        return None
    if keys:
        for name, df in datasets.items():
            if _dataset_has_columns(df, keys):
                if not column or column in set(str(c) for c in df.columns):
                    reason = f"auto-selected dataset '{name}' based on keys {keys} and column '{column or 'inferred'}'"
                    return name, df, keys, column, reason
    for name, df in datasets.items():
        inf_keys = _infer_keys(df)
        inf_col = _infer_date_col(df)
        if inf_keys and inf_col:
            reason = f"auto-selected dataset '{name}' by inferred keys {inf_keys} and date column '{inf_col}'"
            return name, df, inf_keys, inf_col, reason
    return None




import html as html_lib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional

import openpyxl
import pandas as pd
import yaml
from lxml import etree

from settings import Settings, get_settings


def _sanitize_json_value(val: Any) -> Any:
    """Convert pandas/float NaN and Inf values to None for strict JSON compliance."""
    if val is None:
        return None
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return None
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(val, dict):
        return {str(k): _sanitize_json_value(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_sanitize_json_value(v) for v in val]
    return val


def _enforce_dataframe_budget(df: pd.DataFrame, settings: Settings) -> None:
    rows, cols = df.shape
    if rows > settings.max_data_rows:
        raise ValueError(f"Row count ({rows:,}) exceeds the {settings.max_data_rows:,} row limit.")
    if cols > settings.max_data_columns:
        raise ValueError(f"Column count ({cols:,}) exceeds the {settings.max_data_columns:,} column limit.")
    if rows * cols > settings.max_data_cells:
        raise ValueError(f"Total cell count ({rows * cols:,}) exceeds the {settings.max_data_cells:,} cell limit.")


def _read_xml_safe(input_path: Path, settings: Settings) -> pd.DataFrame:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, dtd_validation=False, load_dtd=False)
    tree = etree.parse(str(input_path), parser)
    root = tree.getroot()
    records: List[Dict[str, Any]] = []
    for child in root:
        if len(records) >= settings.max_data_rows:
            raise ValueError(f"XML record count exceeds the {settings.max_data_rows:,} row limit.")
        row: Dict[str, Any] = {}
        for elem in child:
            row[elem.tag] = elem.text
        if not row and child.text and child.text.strip():
            row[child.tag] = child.text.strip()
        if row:
            records.append(row)
    return pd.DataFrame(records)


def _read_dataframe(
    input_path: Path,
    src_ext: str,
    options: Dict[str, Any],
    settings: Settings,
) -> pd.DataFrame:
    preserve_text = bool(options.get("preserve_text_identifiers", True))
    dtype_arg = str if preserve_text else None

    if src_ext == "csv":
        return pd.read_csv(input_path, dtype=dtype_arg, nrows=settings.max_data_rows + 1)

    if src_ext == "xlsx":
        sheet = options.get("sheet_name") or 0
        return pd.read_excel(
            input_path,
            sheet_name=sheet,
            engine="openpyxl",
            dtype=dtype_arg,
            nrows=settings.max_data_rows + 1,
        )

    if src_ext == "json":
        with open(input_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return pd.json_normalize(data)
        if isinstance(data, dict):
            return pd.json_normalize([data])
        return pd.DataFrame({"value": [data]})

    if src_ext in ("yaml", "yml"):
        with open(input_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if isinstance(data, list):
            return pd.json_normalize(data)
        if isinstance(data, dict):
            return pd.json_normalize([data])
        return pd.DataFrame({"value": [data]})

    if src_ext == "xml":
        return _read_xml_safe(input_path, settings)

    raise ValueError(f"Unsupported data input format: {src_ext}")


def _write_safe_xlsx(df: pd.DataFrame, output_path: Path) -> None:
    """Write DataFrame to XLSX with formula-injection protection (literal string cells)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"

    headers = [str(col) for col in df.columns]
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.value = h
        cell.data_type = "s"

    for row_idx, row_vals in enumerate(df.itertuples(index=False, name=None), start=2):
        for col_idx, val in enumerate(row_vals, start=1):
            clean_val = _sanitize_json_value(val)
            cell = ws.cell(row=row_idx, column=col_idx)
            if clean_val is None:
                cell.value = None
            elif isinstance(clean_val, bool):
                cell.value = clean_val
            elif isinstance(clean_val, (int, float)):
                cell.value = clean_val
            else:
                # Always store strings explicitly as 's' so '=1+1' never becomes a formula 'f'
                cell.value = str(clean_val)
                cell.data_type = "s"

    wb.save(output_path)


def convert_data(
    input_path: Path,
    target_ext: str,
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
    settings: Optional[Settings] = None,
) -> Path:
    """Convert structured data files (CSV, XLSX, JSON, YAML, XML) between formats."""
    cfg = settings or get_settings()
    options = options or {}
    src_ext = input_path.suffix.lower().lstrip(".")
    target_ext = target_ext.lower().lstrip(".")

    df = _read_dataframe(input_path, src_ext, options, cfg)
    _enforce_dataframe_budget(df, cfg)

    if target_ext == "csv":
        df.to_csv(output_path, index=False, encoding="utf-8")
    elif target_ext == "xlsx":
        _write_safe_xlsx(df, output_path)
    elif target_ext == "json":
        raw_records = df.to_dict(orient="records")
        clean_records = _sanitize_json_value(raw_records)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(clean_records, f, indent=2, ensure_ascii=False, allow_nan=False, default=str)
    elif target_ext in ("yaml", "yml"):
        raw_records = df.to_dict(orient="records")
        clean_records = _sanitize_json_value(raw_records)
        with open(output_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(clean_records, f, allow_unicode=True, sort_keys=False)
    elif target_ext == "xml":
        df.to_xml(output_path, index=False)
    elif target_ext == "html":
        html_table = df.to_html(index=False, border=1, classes="data-table", escape=True)
        full_html = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<style>body{font-family:system-ui,sans-serif;padding:24px;}"
            "table{border-collapse:collapse;width:100%;}"
            "th,td{border:1px solid #cbd5e1;padding:8px 12px;text-align:left;}"
            "th{background:#f1f5f9;}</style></head><body>"
            f"{html_table}</body></html>"
        )
        output_path.write_text(full_html, encoding="utf-8")
    else:
        raise ValueError(f"Unsupported data target format: {target_ext}")

    return output_path

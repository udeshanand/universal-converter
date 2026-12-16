import json
from pathlib import Path
from typing import Any, Dict, Optional
import pandas as pd
import yaml


DATA_EXTENSIONS = {"csv", "xlsx", "xls", "json", "yaml", "yml", "xml"}
DATA_TARGETS = ["csv", "xlsx", "json", "yaml", "xml", "html"]


def _read_dataframe(input_path: Path, src_ext: str) -> pd.DataFrame:
    if src_ext == "csv":
        return pd.read_csv(input_path)
    if src_ext in ("xlsx", "xls"):
        return pd.read_excel(input_path)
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
        return pd.read_xml(input_path)
    raise ValueError(f"Unsupported data input format: {src_ext}")


def convert_data(
    input_path: Path,
    target_ext: str,
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
) -> Path:
    """Convert structured data files (CSV, XLSX, JSON, YAML, XML) between formats."""
    src_ext = input_path.suffix.lower().lstrip(".")
    target_ext = target_ext.lower().lstrip(".")

    df = _read_dataframe(input_path, src_ext)

    if target_ext == "csv":
        df.to_csv(output_path, index=False, encoding="utf-8")
    elif target_ext == "xlsx":
        df.to_excel(output_path, index=False, engine="openpyxl")
    elif target_ext == "json":
        records = df.to_dict(orient="records")
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2, ensure_ascii=False, default=str)
    elif target_ext in ("yaml", "yml"):
        records = df.to_dict(orient="records")
        with open(output_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(records, f, allow_unicode=True, sort_keys=False)
    elif target_ext == "xml":
        df.to_xml(output_path, index=False)
    elif target_ext == "html":
        html_table = df.to_html(index=False, border=1, classes="data-table")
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

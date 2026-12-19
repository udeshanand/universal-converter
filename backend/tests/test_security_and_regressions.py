import io
import json
import os
import time
import zipfile
from pathlib import Path

import openpyxl
import pymupdf
import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from PIL import Image

from admission import BoundedRateLimiter
from app import app
from converters import convert_file
from settings import Settings
from workspace import JobWorkspace, sweep_orphan_workspaces


@pytest.fixture
def client():
    # Reset pre-parse admission limiter between test cases so functional tests don't trip 10/min
    middleware = app.middleware_stack
    while middleware is not None:
        if hasattr(middleware, "_limiter"):
            middleware._limiter = None
        middleware = getattr(middleware, "app", None)
    return TestClient(app)


def test_c01_pre_parse_content_length_rejection(client):
    res = client.post(
        "/api/convert",
        headers={"Content-Length": str(500 * 1024 * 1024)},
        data={"target_format": "png"},
    )
    assert res.status_code == 413
    body = res.json()
    assert body["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert "requestId" in body["error"]


def test_c02_m01_image_dimension_and_target_validation(client, tmp_path: Path):
    img_path = tmp_path / "tiny.png"
    Image.new("RGB", (16, 16), (10, 20, 30)).save(img_path, format="PNG")

    # M01: h-t-m-l must be rejected, not silently stripped
    with open(img_path, "rb") as f:
        res = client.post(
            "/api/convert",
            files={"files": ("tiny.png", f, "image/png")},
            data={"target_format": "h-t-m-l"},
        )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "INVALID_FORMAT"

    # C02: negative width rejected
    with open(img_path, "rb") as f:
        res = client.post(
            "/api/convert",
            files={"files": ("tiny.png", f, "image/png")},
            data={"target_format": "webp", "width": "-50"},
        )
    assert res.status_code == 422

    # C02: huge width rejected before allocation
    with open(img_path, "rb") as f:
        res = client.post(
            "/api/convert",
            files={"files": ("tiny.png", f, "image/png")},
            data={"target_format": "webp", "width": "50000", "height": "50000", "keep_aspect": "false"},
        )
    assert res.status_code in (400, 422)


def test_h01_bounded_rate_limiter_and_header_spoof():
    cfg = Settings(rate_limit_per_min=2, global_jobs_per_min=100, rate_bucket_capacity=16)
    limiter = BoundedRateLimiter(cfg)

    assert limiter.check_and_record("1.1.1.1")[0] is True
    assert limiter.check_and_record("1.1.1.1")[0] is True
    allowed, retry = limiter.check_and_record("1.1.1.1")
    assert allowed is False
    assert retry >= 1

    # Verify LRU capacity bound prevents unbounded memory growth
    for i in range(25):
        limiter.check_and_record(f"10.0.0.{i}")
    assert len(limiter._buckets) <= 16


def test_h07_orphan_workspace_sweep(tmp_path: Path):
    import tempfile
    orphan = Path(tempfile.mkdtemp(prefix="ufc_job_test_orphan_"))
    (orphan / "secret.txt").write_text("temp", encoding="utf-8")
    old_time = time.time() - 3600
    os.utime(orphan, (old_time, old_time))

    cleaned = sweep_orphan_workspaces(ttl_seconds=60)
    assert cleaned >= 1
    assert not orphan.exists()


def test_h08_p02_upload_collision_does_not_overwrite(client):
    res = client.post(
        "/api/convert",
        files=[
            ("files", ("a_2.txt", b"FIRST", "text/plain")),
            ("files", ("a.txt", b"SECOND", "text/plain")),
            ("files", ("a.txt", b"THIRD", "text/plain")),
        ],
        data={"target_format": "html"},
    )
    assert res.status_code == 200
    with zipfile.ZipFile(io.BytesIO(res.content)) as zf:
        names = zf.namelist()
        assert len(names) == 3
        assert len(set(names)) == 3
        contents = [zf.read(n).decode("utf-8") for n in names]
        assert any("FIRST" in c for c in contents)
        assert any("SECOND" in c for c in contents)
        assert any("THIRD" in c for c in contents)


def test_h09_p01_same_stem_different_extensions_do_not_overwrite(client):
    res = client.post(
        "/api/convert",
        files=[
            ("files", ("report.txt", b"FIRST_TXT", "text/plain")),
            ("files", ("report.md", b"# SECOND_MD", "text/markdown")),
        ],
        data={"target_format": "html"},
    )
    assert res.status_code == 200
    with zipfile.ZipFile(io.BytesIO(res.content)) as zf:
        names = zf.namelist()
        assert len(names) == 2
        assert len(set(names)) == 2
        contents = [zf.read(n).decode("utf-8") for n in names]
        assert any("FIRST_TXT" in c for c in contents)
        assert any("SECOND_MD" in c for c in contents)


def test_h10_p10_disguised_gif_as_png_rejected(client):
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (255, 0, 0)).save(buf, format="GIF")
    res = client.post(
        "/api/convert",
        files={"files": ("fake.png", buf.getvalue(), "image/png")},
        data={"target_format": "jpg"},
    )
    assert res.status_code == 415
    assert res.json()["error"]["code"] == "FORMAT_MISMATCH"


def test_h11_p06_malformed_pdf_hides_internal_paths(client):
    res = client.post(
        "/api/convert",
        files={"files": ("bad.pdf", b"%PDF-1.4\nnot actually valid pdf", "application/pdf")},
        data={"target_format": "txt"},
    )
    assert res.status_code in (400, 422)
    text = res.text
    assert "ufc_job_" not in text
    assert "Temp" not in text
    assert res.json()["error"]["requestId"]


def test_h12_h14_m11_data_safety_and_fidelity(tmp_path: Path):
    csv_path = tmp_path / "test.csv"
    csv_path.write_text("id,formula,score\n0001,=1+1,\n0002,hello,42\n", encoding="utf-8")

    # H12 & H14: CSV -> XLSX preserves '0001' and stores '=1+1' as literal string 's'
    xlsx_path = convert_file(csv_path, "xlsx", tmp_path / "out.xlsx")
    wb = openpyxl.load_workbook(xlsx_path)
    ws = wb.active
    assert ws["A2"].value == "0001"
    assert ws["B2"].data_type == "s"
    assert ws["B2"].value == "=1+1"

    # M11: CSV -> JSON produces strict valid JSON with null instead of bare NaN
    json_path = convert_file(csv_path, "json", tmp_path / "out.json")
    raw_json = json_path.read_text(encoding="utf-8")
    assert "NaN" not in raw_json
    parsed = json.loads(raw_json)
    assert parsed[0]["id"] == "0001"
    assert parsed[0]["score"] is None


def test_h13_p03_markdown_to_html_strips_scripts(tmp_path: Path):
    md_path = tmp_path / "xss.md"
    md_path.write_text("# Title\n\n<script>alert('xss')</script>\n\n[link](javascript:alert(1))\n", encoding="utf-8")
    html_path = convert_file(md_path, "html", tmp_path / "xss.html")
    html_out = html_path.read_text(encoding="utf-8")
    assert "<script>" not in html_out.lower()
    assert "javascript:" not in html_out.lower()
    assert "Title" in html_out


def test_h15_p08_p09_document_order_and_html_blocks(tmp_path: Path):
    # P09: DOCX paragraph -> table -> paragraph order preserved
    docx_path = tmp_path / "ordered.docx"
    doc = DocxDocument()
    doc.add_paragraph("BEFORE")
    tbl = doc.add_table(rows=1, cols=1)
    tbl.cell(0, 0).text = "MIDDLE"
    doc.add_paragraph("AFTER")
    doc.save(str(docx_path))

    txt_out = convert_file(docx_path, "txt", tmp_path / "ordered.txt").read_text(encoding="utf-8")
    assert txt_out.index("BEFORE") < txt_out.index("MIDDLE") < txt_out.index("AFTER")

    # P08: HTML heading + table + div + paragraph preserved
    html_path = tmp_path / "mixed.html"
    html_path.write_text(
        "<html><body><h1>HEADING</h1><table><tr><td>CELL</td></tr></table><div>DIVTEXT</div><p>PARA</p></body></html>",
        encoding="utf-8",
    )
    html_txt = convert_file(html_path, "txt", tmp_path / "mixed.txt").read_text(encoding="utf-8")
    for token in ("HEADING", "CELL", "DIVTEXT", "PARA"):
        assert token in html_txt


def test_m03_m14_response_headers_and_mime(client):
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), (0, 128, 255)).save(buf, format="PNG")
    res = client.post(
        "/api/convert",
        files={"files": ("pic.png", buf.getvalue(), "image/png")},
        data={"target_format": "webp"},
    )
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("image/webp")
    assert res.headers.get("cache-control") == "no-store"
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("x-request-id")


def test_h17_health_readiness_and_metrics(client):
    assert client.get("/health/live").status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"
    m = client.get("/api/metrics")
    assert m.status_code == 200
    assert "active_jobs" in m.json()

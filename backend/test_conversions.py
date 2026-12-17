from pathlib import Path
from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app import app
from converters import convert_file, convert_multiple_images_to_pdf


@pytest.fixture
def sample_files(tmp_path: Path):
    # Sample PNG image
    img_path = tmp_path / "sample.png"
    img = Image.new("RGBA", (120, 80), (64, 128, 255, 200))
    img.save(img_path, format="PNG")

    # Second image
    img2_path = tmp_path / "sample2.jpg"
    Image.new("RGB", (100, 100), (255, 100, 50)).save(img2_path, format="JPEG")

    # Sample Markdown
    md_path = tmp_path / "notes.md"
    md_path.write_text("# Hello World\n\nThis is a **test** document.\n", encoding="utf-8")

    # Sample CSV
    csv_path = tmp_path / "data.csv"
    csv_path.write_text("name,score\nAlice,95\nBob,88\n", encoding="utf-8")

    return {
        "dir": tmp_path,
        "png": img_path,
        "jpg": img2_path,
        "md": md_path,
        "csv": csv_path,
    }


def test_image_conversions(sample_files):
    out_dir = sample_files["dir"] / "out_img"
    out_dir.mkdir()

    for target in ["jpg", "webp", "bmp", "ico", "pdf"]:
        out = convert_file(sample_files["png"], target, out_dir, {"quality": 85, "width": 60})
        assert out.exists()
        assert out.stat().st_size > 0

    merged = out_dir / "merged.pdf"
    convert_multiple_images_to_pdf([sample_files["png"], sample_files["jpg"]], merged)
    assert merged.exists()
    assert merged.stat().st_size > 0


def test_document_roundtrip_pdf_docx(sample_files):
    out_dir = sample_files["dir"] / "out_doc"
    out_dir.mkdir()

    # MD -> DOCX -> PDF -> DOCX
    docx_file = convert_file(sample_files["md"], "docx", out_dir)
    assert docx_file.exists()

    pdf_file = convert_file(docx_file, "pdf", out_dir)
    assert pdf_file.exists()

    back_to_docx = convert_file(pdf_file, "docx", out_dir)
    assert back_to_docx.exists()
    assert back_to_docx.stat().st_size > 0

    # PDF -> PNG
    png_out = convert_file(pdf_file, "png", out_dir, {"dpi": 100})
    assert png_out.exists()


def test_data_conversions(sample_files):
    out_dir = sample_files["dir"] / "out_data"
    out_dir.mkdir()

    xlsx = convert_file(sample_files["csv"], "xlsx", out_dir)
    assert xlsx.exists()

    js = convert_file(xlsx, "json", out_dir)
    assert js.exists()

    yml = convert_file(js, "yaml", out_dir)
    assert yml.exists()

    xml = convert_file(yml, "xml", out_dir)
    assert xml.exists()


def test_api_endpoints(sample_files):
    client = TestClient(app)

    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json() == {"status": "ok"}

    res = client.get("/")
    assert res.status_code == 200

    fmt_res = client.get("/api/formats")
    assert fmt_res.status_code == 200
    data = fmt_res.json()
    assert "pdf" in data["formats"]
    assert "docx" in data["formats"]["pdf"]["targets"]

    with open(sample_files["png"], "rb") as f:
        conv_res = client.post(
            "/api/convert",
            files={"files": ("sample.png", f, "image/png")},
            data={"target_format": "webp", "quality": "80"},
        )
    assert conv_res.status_code == 200
    assert len(conv_res.content) > 0


def test_pdf_toolkit(sample_files):
    client = TestClient(app)
    out_dir = sample_files["dir"] / "pdf_tools"
    out_dir.mkdir()

    pdf1 = convert_file(sample_files["png"], "pdf", out_dir)
    pdf2 = convert_file(sample_files["jpg"], "pdf", out_dir)

    with open(pdf1, "rb") as f1, open(pdf2, "rb") as f2:
        merge_res = client.post(
            "/api/pdf/merge",
            files=[
                ("files", ("a.pdf", f1, "application/pdf")),
                ("files", ("b.pdf", f2, "application/pdf")),
            ],
        )
    assert merge_res.status_code == 200
    merged_path = out_dir / "merged.pdf"
    merged_path.write_bytes(merge_res.content)

    with open(merged_path, "rb") as mf:
        split_res = client.post(
            "/api/pdf/split",
            files={"file": ("merged.pdf", mf, "application/pdf")},
            data={"pages": "1"},
        )
    assert split_res.status_code == 200
    assert len(split_res.content) > 0

    with open(merged_path, "rb") as mf:
        cmp_res = client.post(
            "/api/pdf/compress",
            files={"file": ("merged.pdf", mf, "application/pdf")},
        )
    assert cmp_res.status_code == 200
    assert len(cmp_res.content) > 0

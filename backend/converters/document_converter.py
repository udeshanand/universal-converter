import html as html_lib
import io
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional


DOCUMENT_EXTENSIONS = {"pdf", "docx", "txt", "md", "html", "htm"}

DOCUMENT_TARGETS_BY_SRC = {
    "pdf": ["docx", "txt", "md", "html", "png", "jpg"],
    "docx": ["pdf", "txt", "md", "html"],
    "txt": ["pdf", "docx", "md", "html"],
    "md": ["pdf", "docx", "html", "txt"],
    "html": ["pdf", "docx", "md", "txt"],
    "htm": ["pdf", "docx", "md", "txt"],
}


def _render_paragraphs_to_pdf(blocks: List[Dict[str, Any]], output_path: Path) -> None:
    """Render structured blocks (headings, paragraphs, tables) into a clean PDF."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=letter,
        rightMargin=54,
        leftMargin=54,
        topMargin=54,
        bottomMargin=54,
    )
    styles = getSampleStyleSheet()
    body_style = ParagraphStyle(
        "CustomBody",
        parent=styles["Normal"],
        fontSize=10.5,
        leading=15,
        spaceAfter=8,
    )
    h1_style = ParagraphStyle(
        "CustomH1",
        parent=styles["Heading1"],
        fontSize=18,
        leading=22,
        spaceAfter=10,
        spaceBefore=12,
    )
    h2_style = ParagraphStyle(
        "CustomH2",
        parent=styles["Heading2"],
        fontSize=14,
        leading=18,
        spaceAfter=8,
        spaceBefore=10,
    )
    h3_style = ParagraphStyle(
        "CustomH3",
        parent=styles["Heading3"],
        fontSize=12,
        leading=16,
        spaceAfter=6,
        spaceBefore=8,
    )

    story = []
    for block in blocks:
        btype = block["type"]
        if btype == "heading":
            level = block.get("level", 1)
            text = html_lib.escape(block["text"]).replace("\n", "<br/>")
            style = h1_style if level <= 1 else (h2_style if level == 2 else h3_style)
            story.append(Paragraph(text, style))
        elif btype == "paragraph":
            text = html_lib.escape(block["text"]).replace("\n", "<br/>")
            if text.strip():
                story.append(Paragraph(text, body_style))
            else:
                story.append(Spacer(1, 6))
        elif btype == "table":
            rows = block["rows"]
            if rows:
                t = Table(rows, hAlign="LEFT")
                t.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ff")),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                            ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                            ("PADDING", (0, 0), (-1, -1), 6),
                        ]
                    )
                )
                story.append(t)
                story.append(Spacer(1, 10))

    if not story:
        story.append(Paragraph("(Empty document)", body_style))

    doc.build(story)


def _docx_to_blocks(input_path: Path) -> List[Dict[str, Any]]:
    from docx import Document as DocxDocument
    docx_doc = DocxDocument(str(input_path))
    blocks: List[Dict[str, Any]] = []

    for para in docx_doc.paragraphs:
        text = para.text
        style_name = (para.style.name or "").lower() if para.style else ""
        if "heading 1" in style_name or style_name == "title":
            blocks.append({"type": "heading", "level": 1, "text": text})
        elif "heading 2" in style_name:
            blocks.append({"type": "heading", "level": 2, "text": text})
        elif "heading" in style_name:
            blocks.append({"type": "heading", "level": 3, "text": text})
        else:
            blocks.append({"type": "paragraph", "text": text})

    for table in docx_doc.tables:
        rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        if rows:
            blocks.append({"type": "table", "rows": rows})

    return blocks


def _text_to_docx(text: str, output_path: Path) -> None:
    from docx import Document as DocxDocument
    doc = DocxDocument()
    for line in text.splitlines():
        doc.add_paragraph(line)
    doc.save(str(output_path))


def _markdown_to_docx(md_text: str, output_path: Path) -> None:
    from docx import Document as DocxDocument
    doc = DocxDocument()
    for line in md_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("### "):
            doc.add_heading(stripped[4:], level=3)
        elif stripped.startswith("## "):
            doc.add_heading(stripped[3:], level=2)
        elif stripped.startswith("# "):
            doc.add_heading(stripped[2:], level=1)
        else:
            doc.add_paragraph(line)
    doc.save(str(output_path))


def _html_to_blocks(html_text: str) -> List[Dict[str, Any]]:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html_text, "lxml")
    blocks: List[Dict[str, Any]] = []
    body = soup.body or soup
    for el in body.find_all(["h1", "h2", "h3", "h4", "p", "li", "pre"], recursive=True):
        txt = el.get_text(" ", strip=True)
        if not txt:
            continue
        if el.name == "h1":
            blocks.append({"type": "heading", "level": 1, "text": txt})
        elif el.name == "h2":
            blocks.append({"type": "heading", "level": 2, "text": txt})
        elif el.name in ("h3", "h4"):
            blocks.append({"type": "heading", "level": 3, "text": txt})
        else:
            prefix = "• " if el.name == "li" else ""
            blocks.append({"type": "paragraph", "text": f"{prefix}{txt}"})
    if not blocks:
        plain = soup.get_text("\n", strip=True)
        for line in plain.splitlines():
            blocks.append({"type": "paragraph", "text": line})
    return blocks


def _find_soffice() -> Optional[str]:
    """Locate LibreOffice soffice binary if installed."""
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    for win_path in (
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ):
        if Path(win_path).exists():
            return win_path
    return None


def _convert_with_libreoffice(input_path: Path, target_ext: str, output_path: Path) -> bool:
    """Convert document using LibreOffice headless for high-fidelity layout preservation."""
    soffice = _find_soffice()
    if not soffice:
        return False
    try:
        proc = subprocess.run(
            [
                soffice,
                "--headless",
                "--norestore",
                "--convert-to",
                target_ext,
                "--outdir",
                str(output_path.parent),
                str(input_path),
            ],
            capture_output=True,
            text=True,
            timeout=90,
        )
        expected = output_path.parent / f"{input_path.stem}.{target_ext}"
        if proc.returncode == 0 and expected.exists() and expected.stat().st_size > 0:
            if expected != output_path:
                expected.replace(output_path)
            return True
    except Exception:
        pass
    return False


def _clean_font_name(raw_font: str) -> str:
    """Strip PDF subset prefix like 'ABCDEE+Calibri-Bold' -> 'Calibri'."""
    name = raw_font.split("+", 1)[-1]
    for suffix in ("-BoldItalic", "-BoldOblique", "-Bold", "-Italic", "-Oblique", "-Regular", ",Bold", ",Italic"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    return name.strip() or "Calibri"


def _bbox_inside_any(bbox: tuple, regions: List[tuple]) -> bool:
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return any(rx0 <= cx <= rx1 and ry0 <= cy <= ry1 for rx0, ry0, rx1, ry1 in regions)


def _pdf_to_docx_lightweight(input_path: Path, output_path: Path) -> None:
    """Low-memory rich PDF -> DOCX converter using PyMuPDF + python-docx (preserves fonts, colors, tables, images)."""
    import fitz
    from docx import Document as DocxDocument
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor

    docx_doc = DocxDocument()
    with fitz.open(str(input_path)) as pdf_doc:
        for page_idx, page in enumerate(pdf_doc):
            if page_idx == 0:
                sec = docx_doc.sections[0]
                sec.page_width = Pt(page.rect.width)
                sec.page_height = Pt(page.rect.height)
                sec.left_margin = Inches(0.6)
                sec.right_margin = Inches(0.6)
                sec.top_margin = Inches(0.55)
                sec.bottom_margin = Inches(0.55)
            else:
                docx_doc.add_page_break()

            page_w = page.rect.width
            table_regions: List[tuple] = []
            items: List[tuple] = []  # (y0, x0, kind, payload)

            # 1. Detect tables via PyMuPDF (no OpenCV required)
            try:
                tables = page.find_tables()
                for tbl in tables:
                    table_regions.append(tbl.bbox)
                    rows = tbl.extract()
                    if rows:
                        items.append((tbl.bbox[1], tbl.bbox[0], "table", rows))
            except Exception:
                pass

            # 2. Extract rich text blocks (outside table regions)
            text_dict = page.get_text("dict")
            for block in text_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                bbox = tuple(block.get("bbox", (0, 0, 0, 0)))
                if table_regions and _bbox_inside_any(bbox, table_regions):
                    continue
                lines = block.get("lines", [])
                if not lines:
                    continue
                items.append((bbox[1], bbox[0], "text_block", (bbox, lines)))

            # 3. Extract embedded images in vertical reading order
            seen_xrefs = set()
            for img_info in page.get_image_info(xrefs=True):
                xref = img_info.get("xref", 0)
                if not xref or xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                bbox = tuple(img_info.get("bbox", (0, 0, 0, 0)))
                items.append((bbox[1], bbox[0], "image", (xref, bbox)))

            items.sort(key=lambda it: (round(it[0], 1), round(it[1], 1)))
            has_content = False

            for _, _, kind, payload in items:
                if kind == "table":
                    rows = payload
                    ncols = max(len(r) for r in rows)
                    if ncols == 0:
                        continue
                    has_content = True
                    word_tbl = docx_doc.add_table(rows=len(rows), cols=ncols)
                    word_tbl.style = "Table Grid"
                    for r_idx, row in enumerate(rows):
                        for c_idx in range(ncols):
                            val = row[c_idx] if c_idx < len(row) and row[c_idx] is not None else ""
                            word_tbl.cell(r_idx, c_idx).text = str(val).strip()

                elif kind == "text_block":
                    bbox, lines = payload
                    p = docx_doc.add_paragraph()
                    p.paragraph_format.space_before = Pt(1)
                    p.paragraph_format.space_after = Pt(3)

                    # Detect approximate center/right alignment
                    bx0, _, bx1, _ = bbox
                    block_center = (bx0 + bx1) / 2
                    if abs(block_center - page_w / 2) < 28 and (bx1 - bx0) < page_w * 0.72 and bx0 > page_w * 0.15:
                        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    elif bx0 > page_w * 0.55 and bx1 > page_w * 0.8:
                        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT

                    for l_idx, line in enumerate(lines):
                        if l_idx > 0:
                            p.add_run(" ")
                        for span in line.get("spans", []):
                            txt = span.get("text", "")
                            if not txt:
                                continue
                            has_content = True
                            run = p.add_run(txt)
                            raw_font = span.get("font", "")
                            run.font.name = _clean_font_name(raw_font)
                            size = float(span.get("size", 11.0))
                            run.font.size = Pt(max(6.0, min(72.0, size)))
                            flags = int(span.get("flags", 0))
                            run.bold = bool(flags & 16) or ("bold" in raw_font.lower())
                            run.italic = bool(flags & 2) or ("italic" in raw_font.lower()) or ("oblique" in raw_font.lower())
                            color_int = int(span.get("color", 0))
                            if color_int != 0:
                                r = (color_int >> 16) & 255
                                g = (color_int >> 8) & 255
                                b = color_int & 255
                                run.font.color.rgb = RGBColor(r, g, b)

                elif kind == "image":
                    xref, bbox = payload
                    try:
                        img_data = pdf_doc.extract_image(xref)
                        img_bytes = img_data.get("image")
                        if img_bytes:
                            has_content = True
                            w_pts = max(36.0, min(page_w - 72.0, bbox[2] - bbox[0]))
                            docx_doc.add_picture(io.BytesIO(img_bytes), width=Pt(w_pts))
                    except Exception:
                        pass

            # Scanned PDF fallback (no extractable text or images)
            if not has_content:
                pix = page.get_pixmap(dpi=120)
                docx_doc.add_picture(io.BytesIO(pix.tobytes("png")), width=Inches(6.0))

    docx_doc.save(str(output_path))


def _convert_pdf_to_docx_safe(input_path: Path, output_path: Path) -> None:
    """Use lightweight converter on 512MB Render containers; pdf2docx subprocess elsewhere."""
    low_mem = (
        os.getenv("LOW_MEMORY_MODE", "").lower() == "true"
        or os.getenv("RENDER", "").lower() == "true"
    )
    if low_mem:
        _pdf_to_docx_lightweight(input_path, output_path)
        return

    script = (
        "import sys; "
        "from pdf2docx import Converter; "
        "cv = Converter(sys.argv[1]); "
        "cv.convert(sys.argv[2]); "
        "cv.close()"
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", script, str(input_path), str(output_path)],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if proc.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0:
            return
    except Exception:
        pass

    _pdf_to_docx_lightweight(input_path, output_path)


def convert_document(
    input_path: Path,
    target_ext: str,
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
) -> Path:
    """Convert documents between PDF, DOCX, TXT, MD, HTML, and page images."""
    options = options or {}
    src_ext = input_path.suffix.lower().lstrip(".")
    target_ext = target_ext.lower().lstrip(".")

    # --- PDF source ---
    if src_ext == "pdf":
        if target_ext == "docx":
            _convert_pdf_to_docx_safe(input_path, output_path)
            return output_path

        if target_ext in ("txt", "md", "html"):
            import fitz
            with fitz.open(str(input_path)) as pdf_doc:
                if target_ext == "html":
                    pages_html = [page.get_text("html") for page in pdf_doc]
                    combined = "\n<hr/>\n".join(pages_html)
                    output_path.write_text(combined, encoding="utf-8")
                else:
                    pages_txt = [page.get_text("text") for page in pdf_doc]
                    output_path.write_text("\n\n".join(pages_txt), encoding="utf-8")
            return output_path

        if target_ext in ("png", "jpg", "jpeg"):
            import fitz
            dpi = int(options.get("dpi", 150))
            fmt = "png" if target_ext == "png" else "jpeg"
            with fitz.open(str(input_path)) as pdf_doc:
                if len(pdf_doc) == 0:
                    raise ValueError("PDF has no pages")
                if len(pdf_doc) == 1:
                    pix = pdf_doc[0].get_pixmap(dpi=dpi)
                    pix.save(str(output_path))
                    return output_path
                # Multiple pages -> bundle into a ZIP archive
                zip_path = output_path.with_suffix(".zip")
                with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                    for idx, page in enumerate(pdf_doc, start=1):
                        pix = page.get_pixmap(dpi=dpi)
                        img_bytes = pix.tobytes(fmt)
                        ext = "png" if fmt == "png" else "jpg"
                        zf.writestr(f"{input_path.stem}_page_{idx:03d}.{ext}", img_bytes)
                return zip_path

    # --- DOCX source ---
    if src_ext == "docx":
        if target_ext == "pdf":
            if _convert_with_libreoffice(input_path, "pdf", output_path):
                return output_path
            blocks = _docx_to_blocks(input_path)
            _render_paragraphs_to_pdf(blocks, output_path)
            return output_path
        blocks = _docx_to_blocks(input_path)
        if target_ext == "txt":
            lines = []
            for b in blocks:
                if b["type"] == "table":
                    lines.extend(["\t".join(r) for r in b["rows"]])
                else:
                    lines.append(b["text"])
            output_path.write_text("\n".join(lines), encoding="utf-8")
            return output_path
        if target_ext == "md":
            lines = []
            for b in blocks:
                if b["type"] == "heading":
                    lines.append(f"{'#' * b['level']} {b['text']}")
                elif b["type"] == "table":
                    rows = b["rows"]
                    if rows:
                        lines.append("| " + " | ".join(rows[0]) + " |")
                        lines.append("| " + " | ".join(["---"] * len(rows[0])) + " |")
                        for r in rows[1:]:
                            lines.append("| " + " | ".join(r) + " |")
                else:
                    lines.append(b["text"])
            output_path.write_text("\n\n".join(lines), encoding="utf-8")
            return output_path
        if target_ext == "html":
            parts = ["<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>"]
            for b in blocks:
                if b["type"] == "heading":
                    lvl = b["level"]
                    parts.append(f"<h{lvl}>{html_lib.escape(b['text'])}</h{lvl}>")
                elif b["type"] == "table":
                    parts.append("<table border='1' cellspacing='0' cellpadding='6'>")
                    for r in b["rows"]:
                        parts.append("<tr>" + "".join(f"<td>{html_lib.escape(c)}</td>" for c in r) + "</tr>")
                    parts.append("</table>")
                else:
                    parts.append(f"<p>{html_lib.escape(b['text'])}</p>")
            parts.append("</body></html>")
            output_path.write_text("\n".join(parts), encoding="utf-8")
            return output_path

    # --- TXT source ---
    if src_ext == "txt":
        text = input_path.read_text(encoding="utf-8", errors="replace")
        if target_ext == "pdf":
            blocks = [{"type": "paragraph", "text": line} for line in text.splitlines()]
            _render_paragraphs_to_pdf(blocks, output_path)
            return output_path
        if target_ext == "docx":
            _text_to_docx(text, output_path)
            return output_path
        if target_ext == "md":
            output_path.write_text(text, encoding="utf-8")
            return output_path
        if target_ext == "html":
            escaped = "<br/>\n".join(html_lib.escape(line) for line in text.splitlines())
            output_path.write_text(f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body><p>{escaped}</p></body></html>", encoding="utf-8")
            return output_path

    # --- MD source ---
    if src_ext == "md":
        import markdown as md_lib
        md_text = input_path.read_text(encoding="utf-8", errors="replace")
        if target_ext == "html":
            body_html = md_lib.markdown(md_text, extensions=["tables", "fenced_code"])
            output_path.write_text(
                f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>{body_html}</body></html>",
                encoding="utf-8",
            )
            return output_path
        if target_ext == "txt":
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(md_lib.markdown(md_text), "lxml")
            output_path.write_text(soup.get_text("\n"), encoding="utf-8")
            return output_path
        if target_ext == "docx":
            _markdown_to_docx(md_text, output_path)
            return output_path
        if target_ext == "pdf":
            body_html = md_lib.markdown(md_text, extensions=["tables", "fenced_code"])
            blocks = _html_to_blocks(body_html)
            _render_paragraphs_to_pdf(blocks, output_path)
            return output_path

    # --- HTML source ---
    if src_ext in ("html", "htm"):
        html_text = input_path.read_text(encoding="utf-8", errors="replace")
        blocks = _html_to_blocks(html_text)
        if target_ext == "pdf":
            _render_paragraphs_to_pdf(blocks, output_path)
            return output_path
        if target_ext == "docx":
            from docx import Document as DocxDocument
            doc = DocxDocument()
            for b in blocks:
                if b["type"] == "heading":
                    doc.add_heading(b["text"], level=b["level"])
                else:
                    doc.add_paragraph(b["text"])
            doc.save(str(output_path))
            return output_path
        if target_ext == "txt":
            output_path.write_text("\n".join(b["text"] for b in blocks), encoding="utf-8")
            return output_path
        if target_ext == "md":
            lines = []
            for b in blocks:
                if b["type"] == "heading":
                    lines.append(f"{'#' * b['level']} {b['text']}")
                else:
                    lines.append(b["text"])
            output_path.write_text("\n\n".join(lines), encoding="utf-8")
            return output_path

    raise ValueError(f"Unsupported document conversion: {src_ext} -> {target_ext}")


def merge_pdfs(input_paths: List[Path], output_path: Path) -> Path:
    """Merge multiple PDF files into a single PDF."""
    import fitz

    if len(input_paths) < 2:
        raise ValueError("Please upload at least 2 PDF files to merge.")

    merged = fitz.open()
    try:
        for p in input_paths:
            with fitz.open(str(p)) as src:
                merged.insert_pdf(src)
        merged.save(str(output_path), garbage=4, deflate=True)
    finally:
        merged.close()
    return output_path


def _parse_page_ranges(pages_spec: str, total_pages: int) -> List[int]:
    """Parse 1-based page range string like '1-3, 5' into 0-based page indices."""
    indices: List[int] = []
    seen = set()
    for part in pages_spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            pieces = part.split("-", 1)
            start = int(pieces[0].strip())
            end = int(pieces[1].strip())
            if start < 1 or end > total_pages or start > end:
                raise ValueError(f"Invalid page range '{part}' for {total_pages}-page PDF.")
            for p in range(start - 1, end):
                if p not in seen:
                    seen.add(p)
                    indices.append(p)
        else:
            page_num = int(part)
            if page_num < 1 or page_num > total_pages:
                raise ValueError(f"Page {page_num} is out of range (1–{total_pages}).")
            if (page_num - 1) not in seen:
                seen.add(page_num - 1)
                indices.append(page_num - 1)
    if not indices:
        raise ValueError("No valid pages specified.")
    return indices


def split_pdf(input_path: Path, pages_spec: str, output_path: Path) -> Path:
    """Extract specified 1-based pages/ranges from a PDF into a new PDF."""
    import fitz

    with fitz.open(str(input_path)) as src:
        indices = _parse_page_ranges(pages_spec, len(src))
        out = fitz.open()
        try:
            for idx in indices:
                out.insert_pdf(src, from_page=idx, to_page=idx)
            out.save(str(output_path), garbage=4, deflate=True)
        finally:
            out.close()
    return output_path


def compress_pdf(input_path: Path, output_path: Path) -> Path:
    """Compress a PDF by deduplicating objects and deflating streams."""
    import fitz

    with fitz.open(str(input_path)) as src:
        src.save(
            str(output_path),
            garbage=4,
            deflate=True,
            clean=True,
        )
    return output_path

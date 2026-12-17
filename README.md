# UniConvert — Universal File & Photo Converter

A full-stack web application for converting documents, photos/images, spreadsheets/data files, and audio/video files.

## Supported Formats

- **Photos & Images**: `PNG`, `JPG/JPEG`, `WEBP`, `BMP`, `GIF`, `TIFF`, `ICO`, `HEIC/HEIF`, `AVIF` → convert between formats or to `PDF` (including merging multiple photos into one PDF), with quality and resize options.
- **Documents**: `PDF` ↔ `DOCX`, `TXT`, `MD`, `HTML`, plus `PDF` → `PNG`/`JPG`.
- **Spreadsheets & Data**: `CSV` ↔ `XLSX` ↔ `JSON` ↔ `YAML` ↔ `XML` → `HTML`.
- **Audio & Video**: `MP3`, `WAV`, `OGG`, `FLAC`, `AAC`, `M4A`, `MP4`, `WEBM`, `MKV`, `AVI`, `MOV`, `GIF`.

## Running Locally

```bash
cd backend
python -m venv .venv
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

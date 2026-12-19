# UniConvert Studio — Universal File, Photo & PDF Converter

A full-stack web application for converting images, documents, spreadsheets/data files, and audio/video files.
Images (`PNG`, `JPG`, `WEBP`) and PDF Merge/Split run **locally in your browser** without uploading files. Documents, spreadsheets, PDF compression, and media conversions run in **ephemeral, isolated server worker processes** that clean up temporary workspaces after delivery.

## Supported Formats

- **Photos & Images**: `PNG`, `JPG/JPEG`, `WEBP`, `BMP`, `GIF`, `TIFF`, `ICO`, `HEIC/HEIF`, `AVIF` → convert between formats or to `PDF` (including merging multiple photos into one PDF), with quality and resize options.
- **Documents & PDF Toolkit**: `PDF` ↔ `DOCX`, `TXT`, `MD`, `HTML`, `PDF` → `PNG`/`JPG`, plus PDF Merge, Split, and Compress.
- **Spreadsheets & Data**: `CSV` ↔ `XLSX` ↔ `JSON` ↔ `YAML` ↔ `XML` → `HTML` (with leading-zero preservation, strict JSON `null` normalization, and literal spreadsheet cell export).
- **Audio & Video**: `MP3`, `WAV`, `OGG`, `FLAC`, `AAC`, `M4A` (and video formats when `ENABLE_HEAVY_MEDIA=true` in the `full` profile).

## Running Locally

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\uvicorn.exe app:app --host 127.0.0.1 --port 8000
```

### 2. Frontend (Next.js)

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3000` in your browser.

## Profiles & Security Controls

- `APP_PROFILE=render_free`: Bounded for 512 MB / 0.1 CPU containers (`MAX_CONCURRENT_JOBS=1`, 5 MB/file, 8 MB total, 10 PDF pages, 4 MP images, `LOW_MEMORY_MODE=true`, `ENABLE_OFFICE=false`, `ENABLE_HEAVY_MEDIA=false`).
- `APP_PROFILE=full`: Self-hosted / local profile with higher budgets and optional LibreOffice / heavy media support.
- Pre-parse ASGI admission enforces `Content-Length`, streaming byte limits, bounded LRU rate limiting, and concurrency permits before multipart parsing.

# UniConvert — Universal File & Photo Converter

Monorepo structured with separate `backend/` (Render Docker) and `frontend/` (Vercel) folders so each platform can target its own Root Directory.

## Project Structure

```text
D:\java\doc_conversion
├── backend/                # Render (Docker) Root Directory
│   ├── converters/         # Image, Document, Data, Media converters
│   ├── app.py              # FastAPI server + CORS + /health
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── .dockerignore
│   └── test_conversions.py
├── frontend/               # Vercel Root Directory
│   ├── index.html
│   ├── styles.css
│   ├── config.js           # Set API_BASE_URL to your Render URL
│   ├── app.js
│   └── vercel.json
├── render.yaml             # Render Blueprint (rootDir: backend)
└── README.md
```

---

## Deploying Backend on Render (Docker)

1. Push `D:\java\doc_conversion` to GitHub/GitLab.
2. In **Render**, click **New +** → **Web Service** (or **Blueprint** to auto-read `render.yaml`).
3. When configuring manually, set:
   - **Root Directory**: `backend`
   - **Runtime**: `Docker`
4. Optional environment variable (recommended after Vercel deploy):
   - `ALLOWED_ORIGINS` = `https://your-vercel-app.vercel.app` (defaults to `*`)
5. Deploy and copy your Render URL (e.g. `https://uniconvert-api.onrender.com`).

---

## Deploying Frontend on Vercel

1. Open `frontend/config.js` and set `API_BASE_URL` to your Render URL:
   ```js
   window.APP_CONFIG = {
     API_BASE_URL: "https://uniconvert-api.onrender.com",
   };
   ```
2. Push the change to your repository.
3. In **Vercel**, click **Add New Project**, import your repository, and set:
   - **Root Directory**: `frontend`
   - **Framework Preset**: `Other` (no build command needed)
4. Click **Deploy**!

---

## Running Locally

```powershell
cd D:\java\doc_conversion\backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 in your browser (keep `API_BASE_URL: ""` in `frontend/config.js` for local same-origin mode).

## Running Tests

```powershell
cd D:\java\doc_conversion\backend
.\.venv\Scripts\pytest.exe test_conversions.py -v
```

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp

# Install ffmpeg (media), LibreOffice Writer + metric-compatible Office fonts, and PyMuPDF/OpenCV runtime libs
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libreoffice-writer \
    fontconfig \
    fonts-crosextra-carlito \
    fonts-crosextra-caladea \
    fonts-liberation \
    fonts-dejavu-core \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Map Microsoft Office fonts to metric-compatible Linux fonts so 1-page Word docs don't overflow to 2 pages
RUN printf '%s\n' \
  '<?xml version="1.0"?>' \
  '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">' \
  '<fontconfig>' \
  '  <alias><family>Calibri</family><prefer><family>Carlito</family></prefer></alias>' \
  '  <alias><family>Segoe UI</family><prefer><family>Carlito</family></prefer></alias>' \
  '  <alias><family>Cambria</family><prefer><family>Caladea</family></prefer></alias>' \
  '  <alias><family>Arial</family><prefer><family>Liberation Sans</family></prefer></alias>' \
  '  <alias><family>Times New Roman</family><prefer><family>Liberation Serif</family></prefer></alias>' \
  '  <alias><family>Courier New</family><prefer><family>Liberation Mono</family></prefer></alias>' \
  '</fontconfig>' > /etc/fonts/local.conf && fc-cache -f

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY converters ./converters
COPY app.py .

EXPOSE 10000

CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000}"]

FROM python:3.12-slim

ARG INSTALL_OFFICE=false

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libgl1 \
    libglib2.0-0 \
    && if [ "$INSTALL_OFFICE" = "true" ]; then \
        apt-get install -y --no-install-recommends \
            libreoffice-writer \
            fontconfig \
            fonts-crosextra-carlito \
            fonts-crosextra-caladea \
            fonts-liberation \
            fonts-dejavu-core; \
    fi \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd -r uniconvert && useradd -r -g uniconvert -d /tmp -s /sbin/nologin uniconvert

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY converters ./converters
COPY settings.py contracts.py admission.py workspace.py execution.py conversion_worker.py app.py ./

RUN chown -R uniconvert:uniconvert /app
USER uniconvert

EXPOSE 10000

CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]

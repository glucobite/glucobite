FROM python:3.12-slim AS deps
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Model A shadow serving runtime (lightgbm/numpy/scipy) — musí být v deps stage,
# aby se site-packages zkopírovaly do production image. Viz requirements-serving.txt.
COPY backend/requirements-serving.txt .
RUN pip install --no-cache-dir -r requirements-serving.txt

FROM python:3.12-slim AS production
RUN addgroup --system glucobite && adduser --system --group glucobite
# K7-39 (RUN8, 5. 11. 2026): systemove balicky PRED kodem backendu - zmena .py pak
# nezneplatni vrstvu s apt-get (na Raspberry Pi ~2 min navic pri kazde aktualizaci).
# Uzivatel vznika porad PRED apt-get (UID se nesmi posunout). Obsah obrazu stejny.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libgomp1 \
    libgobject-2.0-0 \
    libpango-1.0-0 \
    libpangocairo-1.0-0 \
    libcairo2 \
    libgdk-pixbuf-xlib-2.0-0 \
    libffi-dev \
    shared-mime-info \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=deps /usr/local/lib/python3.12/site-packages \
                 /usr/local/lib/python3.12/site-packages
COPY --from=deps /usr/local/bin /usr/local/bin
COPY backend/ .
RUN mkdir -p /app/data/uploads /app/logs && chown -R glucobite:glucobite /app
USER glucobite
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
  CMD curl -f http://localhost:8765/api/health/live || exit 1
# --workers 1 pro domácí server — žádné sdílené paměti problémy
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8765", \
     "--workers", "1", "--loop", "uvloop"]

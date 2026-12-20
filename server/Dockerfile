# Multi-stage, multi-arch (linux/amd64 + linux/arm64) image for the server.
# Build context is the REPOSITORY ROOT (see docker-compose.yml), because the
# image also includes TERMS_OF_USE.md and, from Phase 2, the /flasher build.

# --- Stage 1: build the React dashboard ------------------------------------
FROM --platform=$BUILDPLATFORM node:20-alpine AS frontend
WORKDIR /src
COPY server/frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY server/frontend/ ./
RUN npm run build

# --- Stage 2: Python runtime -------------------------------------------------
FROM python:3.11-slim
ARG APP_VERSION=0.1.0-dev
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    FRONTEND_DIST=/app/frontend/dist \
    APP_VERSION=${APP_VERSION}

# Spatialite is optional (see app/db.py) but cheap to include.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libsqlite3-mod-spatialite curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY server/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY server/app ./app
COPY TERMS_OF_USE.md ./TERMS_OF_USE.md
COPY --from=frontend /src/dist ./frontend/dist

# Run as an unprivileged user; /data is the only writable place.
RUN useradd --system --uid 10001 tracker && mkdir -p /data && chown tracker /data
USER tracker
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD curl -fs http://localhost:8000/healthz || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

# Multi-stage Dockerfile for 24/7 Church NAS / Mini-PC / Cloud Hosting
FROM node:22-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONUTF8=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    CHURCH_SEARCH_PORT=17865 \
    CHURCH_SEARCH_DATA_DIR=/app/data

WORKDIR /app

# Install minimal system libs for PyMuPDF / Pillow / Korean font rendering
RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-nanum \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt kiwipiepy

COPY core/ ./core/
COPY server/ ./server/
COPY scripts/ ./scripts/
COPY --from=frontend-build /app/frontend/dist ./frontend/dist

RUN useradd --create-home --uid 10001 --shell /bin/sh lexia \
    && mkdir -p /app/data \
    && chown -R lexia:lexia /app

USER lexia

VOLUME ["/app/data"]
EXPOSE 17865

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD curl -fsS http://127.0.0.1:17865/api/profile || exit 1

CMD ["python", "-X", "utf8", "-m", "uvicorn", "server.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "17865"]

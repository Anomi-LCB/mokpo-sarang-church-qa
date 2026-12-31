# Multi-stage build for always-on church mini-PC / Synology / QNAP NAS deployment
FROM rust:1.83-slim AS rust-builder
WORKDIR /build
COPY rust/lexia-vault-cli ./rust/lexia-vault-cli
RUN cargo build --release --manifest-path ./rust/lexia-vault-cli/Cargo.toml

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CHURCH_SEARCH_DATA_DIR=/app/data

RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg \
      curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY core ./core
COPY server ./server
COPY frontend/dist ./frontend/dist
COPY --from=rust-builder /build/rust/lexia-vault-cli/target/release/lexia-vault /usr/local/bin/lexia-vault
RUN chmod +x /usr/local/bin/lexia-vault

VOLUME ["/app/data"]
EXPOSE 17865

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://127.0.0.1:17865/api/readyz || exit 1

CMD ["python", "-X", "utf8", "-m", "uvicorn", "server.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "17865"]

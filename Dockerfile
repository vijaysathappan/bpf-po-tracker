# ==================== Stage 1: Build React Frontend ====================
FROM node:22-alpine AS client-builder
WORKDIR /app/client

COPY client/package.json ./
RUN npm install --no-audit --no-fund

COPY client/ ./
RUN npm run build


# ==================== Stage 2: Python FastAPI Runtime ====================
FROM python:3.13-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=4000 \
    NODE_ENV=production

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --upgrade pip && pip install -r backend/requirements.txt

COPY backend/app ./backend/app
COPY backend/scripts ./backend/scripts
COPY --from=client-builder /app/client/dist ./client/dist

RUN useradd -m -u 10001 bpfuser \
    && mkdir -p /app/backend/data /app/backend/uploads /app/backend/backups \
    && chown -R bpfuser:bpfuser /app

USER bpfuser

EXPOSE 4000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4000/api/health', timeout=3)" || exit 1

CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "4000"]

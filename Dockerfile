FROM node:22-alpine AS web-build
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENV=production \
    PROXYDECK_HOST=0.0.0.0 \
    PROXYDECK_PORT=8765 \
    PROXYDECK_DATA_DIR=/data \
    PROXYDECK_FRONTEND_DIR=/app/web
WORKDIR /app
COPY backend/requirements.lock ./requirements.lock
RUN pip install --no-cache-dir -r requirements.lock \
    && groupadd --gid 10001 proxydeck \
    && useradd --uid 10001 --gid proxydeck --no-create-home proxydeck \
    && mkdir -p /data \
    && chown -R proxydeck:proxydeck /data /app
COPY --chown=proxydeck:proxydeck backend/app ./app
COPY --chown=proxydeck:proxydeck backend/proxydeck_cli.py ./proxydeck_cli.py
COPY --chown=proxydeck:proxydeck --from=web-build /build/dist ./web
USER 10001:10001
VOLUME ["/data"]
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=3)" || exit 1
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8765", "--proxy-headers"]

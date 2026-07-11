FROM node:20-alpine AS frontend-build

WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build


FROM python:3.12-slim AS runtime

ARG APP_VERSION=dev
LABEL org.opencontainers.image.title="Pageturnarr" \
      org.opencontainers.image.description="Self-hosted book and audiobook automation" \
      org.opencontainers.image.version="${APP_VERSION}"

ENV PAGETURNARR_BACKUP_DIR=/config/backups \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PUID=1000 \
    PGID=1000 \
    TZ=Etc/UTC \
    DATABASE_URL=sqlite+aiosqlite:////config/pageturnarr.db \
    BOOKS_ROOT=/books/ebooks \
    AUDIOBOOKS_ROOT=/books/audiobooks

RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates curl gosu tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/ ./
RUN pip install --no-cache-dir .
COPY --from=frontend-build /build/frontend/dist ./static
COPY docker/entrypoint.sh /usr/local/bin/pageturnarr-entrypoint

RUN chmod 0755 /usr/local/bin/pageturnarr-entrypoint \
    && mkdir -p /config/backups /config/settings /books/ebooks /books/audiobooks /downloads

VOLUME ["/config", "/books", "/downloads"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl --fail --silent --show-error http://127.0.0.1:8000/api/system/health >/dev/null || exit 1

ENTRYPOINT ["/usr/local/bin/pageturnarr-entrypoint"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

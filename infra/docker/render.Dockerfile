# syntax=docker/dockerfile:1.7
# Production image for Render: API, Celery worker and beat in one service sharing one disk.
# Runtime dependencies only (no test or lint tools).
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PYTHONPATH=/app/engine/src \
    DJANGO_SETTINGS_MODULE=config.settings.prod \
    UMBRA_STORE_ROOT=/var/lib/umbra/store \
    UMBRA_TMP_ROOT=/tmp/umbra

# libpq: Postgres; ffmpeg: video; redis: bundled queue/cache; pango/fonts: reports
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpq5 ffmpeg redis-server \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 libfontconfig1 fonts-dejavu-core \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --create-home --shell /usr/sbin/nologin umbra

WORKDIR /app
COPY engine/pyproject.toml engine/pyproject.toml
COPY engine/src engine/src
COPY backend/requirements.txt backend/
RUN pip install "./engine[ml]" -r backend/requirements.txt

COPY backend backend
COPY infra/render/start.sh infra/render/run.sh /app/infra/render/
RUN chmod 0755 /app/infra/render/*.sh \
 && mkdir -p /var/lib/umbra/store /tmp/umbra \
 && chown -R umbra:umbra /var/lib/umbra /tmp/umbra

WORKDIR /app/backend
EXPOSE 10000
# Starts as root only to take ownership of the mounted disk, then drops to the umbra user.
CMD ["/app/infra/render/start.sh"]

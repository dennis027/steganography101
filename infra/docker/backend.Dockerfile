# syntax=docker/dockerfile:1.7
# Image for the Django API and Celery workers (same code, different command).
FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120

# libpq: Postgres; ffmpeg: video module; pango/harfbuzz/fonts: WeasyPrint reports
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpq5 ffmpeg \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 libfontconfig1 fonts-dejavu-core \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --create-home --shell /usr/sbin/nologin umbra

WORKDIR /app
COPY engine/pyproject.toml engine/pyproject.toml
COPY engine/src engine/src
COPY backend/requirements.txt backend/requirements-dev.txt backend/
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install "./engine[ml]" -r backend/requirements-dev.txt

COPY backend backend
WORKDIR /app/backend
RUN mkdir -p /var/lib/umbra/store /tmp/umbra && chown -R umbra:umbra /var/lib/umbra /tmp/umbra
USER umbra
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]

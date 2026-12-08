"""Base settings shared by all environments. Secrets come only from the environment."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"Required environment variable {name} is not set")
    return value


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, str(default)))


SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = [h for h in env("DJANGO_ALLOWED_HOSTS", "localhost").split(",") if h]
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o]

# --- Split deployment --------------------------------------------------------------------
# When the SPA is served from another origin (e.g. GitHub Pages), list that origin here. It is
# allowed by CORS (with credentials) and trusted for CSRF; nothing else is.
UMBRA_FRONTEND_ORIGINS = [o.strip().rstrip("/")
                          for o in os.environ.get("UMBRA_FRONTEND_ORIGINS", "").split(",") if o.strip()]
CSRF_TRUSTED_ORIGINS += [o for o in UMBRA_FRONTEND_ORIGINS if o not in CSRF_TRUSTED_ORIGINS]
# Render (and similar hosts) publish the service's public hostname in the environment.
_platform_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")
if _platform_host and _platform_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_platform_host)
# Number of reverse proxies in front of the app that append to X-Forwarded-For.
UMBRA_PROXY_HOPS = max(1, env_int("UMBRA_PROXY_HOPS", 1))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "apps.common",
    "apps.accounts",
    "apps.audit",
    "apps.media_store",
    "apps.operations",
    "apps.analysis",
    "apps.ml_registry",
    "apps.cases",
    "apps.reports",
    "apps.tools",
    "apps.notifications",
    "apps.hashsets",
]

MIDDLEWARE = [
    "apps.common.cors.HealthzMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "apps.common.cors.CorsMiddleware",
    "apps.common.middleware.RequestIdMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.accounts.sessions.SessionTouchMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

def database_from_url(url: str) -> dict[str, object]:
    """Parse a postgres:// URL (as Render and most hosts provide it) into Django settings."""
    from urllib.parse import parse_qs, unquote, urlsplit

    u = urlsplit(url)
    if u.scheme not in {"postgres", "postgresql"}:
        raise RuntimeError("DATABASE_URL must be a postgres:// URL")
    options = {k: v[-1] for k, v in parse_qs(u.query).items() if k in {"sslmode", "sslrootcert"}}
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(u.path.lstrip("/")),
        "USER": unquote(u.username or ""),
        "PASSWORD": unquote(u.password or ""),
        "HOST": u.hostname or "",
        "PORT": str(u.port or 5432),
        "CONN_MAX_AGE": 60,
        "OPTIONS": options,
    }


if os.environ.get("DATABASE_URL"):
    DATABASES = {"default": database_from_url(env("DATABASE_URL"))}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB", "umbra"),
            "USER": env("POSTGRES_USER", "umbra"),
            "PASSWORD": env("POSTGRES_PASSWORD"),
            "HOST": env("POSTGRES_HOST", "postgres"),
            "PORT": env("POSTGRES_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }
# Least-privilege runtime role (Phase 12): when UMBRA_DB_APP_USER is set, the application
# connects as it. Migrations and `setup_db_roles` run with UMBRA_DB_ROLE=owner.
if os.environ.get("UMBRA_DB_APP_USER") and os.environ.get("UMBRA_DB_ROLE", "app") != "owner":
    DATABASES["default"]["USER"] = env("UMBRA_DB_APP_USER")
    DATABASES["default"]["PASSWORD"] = env("UMBRA_DB_APP_PASSWORD")

AUTH_USER_MODEL = "accounts.User"
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

STATIC_URL = "/django-static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Storage -----------------------------------------------------------------
UMBRA_STORE_ROOT = Path(env("UMBRA_STORE_ROOT", str(BASE_DIR / "var" / "store")))
UMBRA_TMP_ROOT = Path(env("UMBRA_TMP_ROOT", "/tmp/umbra"))  # noqa: S108 - tmpfs in containers

# --- Upload limits (NFR-PERF-04) ---------------------------------------------
UMBRA_MAX_IMAGE_BYTES = env_int("UMBRA_MAX_IMAGE_BYTES", 40 * 1024 * 1024)
UMBRA_MAX_IMAGE_PIXELS = env_int("UMBRA_MAX_IMAGE_PIXELS", 50_000_000)
UMBRA_MAX_SYNC_IMAGE_PIXELS = env_int("UMBRA_MAX_SYNC_IMAGE_PIXELS", 25_000_000)
UMBRA_MAX_PAYLOAD_BYTES = env_int("UMBRA_MAX_PAYLOAD_BYTES", 16 * 1024 * 1024)
# Comparison embeds once per algorithm, synchronously: keep covers smaller.
UMBRA_MAX_COMPARE_IMAGE_PIXELS = env_int("UMBRA_MAX_COMPARE_IMAGE_PIXELS", 4_000_000)
UMBRA_MAX_COMPARE_PAYLOAD_BYTES = env_int("UMBRA_MAX_COMPARE_PAYLOAD_BYTES", 256 * 1024)
UMBRA_MAX_AUDIO_BYTES = env_int("UMBRA_MAX_AUDIO_BYTES", 200 * 1024 * 1024)
UMBRA_BATCH_MAX_FILES = env_int("UMBRA_BATCH_MAX_FILES", 50)
UMBRA_BUNDLE_MAX_BYTES = env_int("UMBRA_BUNDLE_MAX_BYTES", 1024 * 1024 * 1024)
UMBRA_HASHSET_MAX_ENTRIES = env_int("UMBRA_HASHSET_MAX_ENTRIES", 2_000_000)
UMBRA_HASHSET_MAX_IMPORT_LINES = env_int("UMBRA_HASHSET_MAX_IMPORT_LINES", 500_000)
UMBRA_HASHSET_MAX_IMPORT_BYTES = env_int("UMBRA_HASHSET_MAX_IMPORT_BYTES", 64 * 1024 * 1024)
UMBRA_MAX_EVIDENCE_BYTES = env_int("UMBRA_MAX_EVIDENCE_BYTES", 200 * 1024 * 1024)
# Synchronous (password-bearing) audio requests: 10 minutes of 48 kHz audio.
UMBRA_MAX_SYNC_AUDIO_BYTES = env_int("UMBRA_MAX_SYNC_AUDIO_BYTES", 128 * 1024 * 1024)
UMBRA_MAX_SYNC_AUDIO_FRAMES = env_int("UMBRA_MAX_SYNC_AUDIO_FRAMES", 48_000 * 60 * 10)
# Synchronous video (passwords never go through the task queue, ADR-003): decoded RGB is held in
# memory several times over, so the cap is on frames × width × height (30M ≈ 10 s of 640×360 at
# 13 fps, or 4 s at 30 fps).
UMBRA_MAX_SYNC_VIDEO_BYTES = env_int("UMBRA_MAX_SYNC_VIDEO_BYTES", 64 * 1024 * 1024)
UMBRA_MAX_SYNC_VIDEO_PIXEL_FRAMES = env_int("UMBRA_MAX_SYNC_VIDEO_PIXEL_FRAMES", 30_000_000)
UMBRA_MAX_SYNC_VIDEO_FRAMES = env_int("UMBRA_MAX_SYNC_VIDEO_FRAMES", 1_800)
# Steganalysis runs in a worker; detectors hold int64 copies, so cap the size.
UMBRA_MAX_ANALYSIS_IMAGE_PIXELS = env_int("UMBRA_MAX_ANALYSIS_IMAGE_PIXELS", 25_000_000)
UMBRA_MAX_ROBUSTNESS_IMAGE_PIXELS = env_int("UMBRA_MAX_ROBUSTNESS_IMAGE_PIXELS", 1_048_576)
UMBRA_MAX_ANALYSIS_AUDIO_FRAMES = env_int("UMBRA_MAX_ANALYSIS_AUDIO_FRAMES", 48_000 * 60 * 30)
UMBRA_MAX_VIDEO_BYTES = env_int("UMBRA_MAX_VIDEO_BYTES", 1024 * 1024 * 1024)
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 200
DATA_UPLOAD_MAX_NUMBER_FILES = 4

# --- Security ------------------------------------------------------------------
SESSION_COOKIE_HTTPONLY = True
# Cross-site SPA (frontend origin listed above) needs SameSite=None cookies (sent only over HTTPS,
# guarded by CORS + CSRF token + Origin check). Same-site deployments keep Strict.
_SAMESITE = os.environ.get("UMBRA_COOKIE_SAMESITE") or ("None" if UMBRA_FRONTEND_ORIGINS else "Strict")
if _SAMESITE not in {"Strict", "Lax", "None"}:
    raise RuntimeError("UMBRA_COOKIE_SAMESITE must be Strict, Lax or None")
SESSION_COOKIE_SAMESITE = _SAMESITE
SESSION_COOKIE_AGE = 8 * 3600
CSRF_COOKIE_SAMESITE = _SAMESITE
CSRF_COOKIE_HTTPONLY = False  # SPA must read it to send X-CSRFToken
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "no-referrer"
X_FRAME_OPTIONS = "DENY"
UMBRA_LOGIN_MAX_FAILURES = env_int("UMBRA_LOGIN_MAX_FAILURES", 5)
UMBRA_LOGIN_LOCKOUT_SECONDS = env_int("UMBRA_LOGIN_LOCKOUT_SECONDS", 900)
UMBRA_LOGIN_IP_ALERT_THRESHOLD = env_int("UMBRA_LOGIN_IP_ALERT_THRESHOLD", 20)
UMBRA_LOGIN_IP_ALERT_WINDOW_SECONDS = env_int("UMBRA_LOGIN_IP_ALERT_WINDOW_SECONDS", 900)
UMBRA_EXTRACTED_RETENTION_HOURS = env_int("UMBRA_EXTRACTED_RETENTION_HOURS", 24)

# --- DRF -----------------------------------------------------------------------
REST_FRAMEWORK = {
    "NUM_PROXIES": UMBRA_PROXY_HOPS,  # throttling identifies clients the same way as client_ip()
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication",
                                       "apps.accounts.tokens.ApiTokenAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.common.errors.problem_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "login": os.environ.get("UMBRA_THROTTLE_LOGIN", "10/min"),
        "stego": os.environ.get("UMBRA_THROTTLE_STEGO", "30/min"),
        "analysis": os.environ.get("UMBRA_THROTTLE_ANALYSIS", "30/min"),
        "search": os.environ.get("UMBRA_THROTTLE_SEARCH", "120/min"),
        "batch": os.environ.get("UMBRA_THROTTLE_BATCH", "120/min"),
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Umbra API",
    "DESCRIPTION": "Steganography, steganalysis and media forensics platform",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAuthenticated"],
    "COMPONENT_SPLIT_REQUEST": True,
}

# --- Celery (ADR-003: IDs only, never secrets) --------------------------------
CELERY_BROKER_URL = env("REDIS_URL", "redis://redis:6379/0")
CELERY_RESULT_BACKEND = None
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SOFT_TIME_LIMIT = env_int("UMBRA_TASK_SOFT_LIMIT", 600)
CELERY_TASK_TIME_LIMIT = env_int("UMBRA_TASK_HARD_LIMIT", 660)
CELERY_TASK_ROUTES = {
    "apps.analysis.tasks.*": {"queue": "analysis"},
    "apps.operations.tasks.*": {"queue": "media"},
    "apps.reports.tasks.*": {"queue": "analysis"},
    "cases.reverify_evidence": {"queue": "analysis"},
    "hashsets.rescan": {"queue": "analysis"},
    "cases.task_reminders": {"queue": "analysis"},
    "apps.ml_registry.tasks.*": {"queue": "ml"},
}
# Retention sweeper (Phase 12): expired payload bytes, orphaned blobs, stale temp files.
CELERY_BEAT_SCHEDULE = {
    "sweep-store": {"task": "media_store.sweep",
                    "schedule": float(env_int("UMBRA_SWEEP_INTERVAL_SECONDS", 3600))},
    # Re-hash every evidence original against its registered SHA-256 (default: daily).
    "reverify-evidence": {"task": "cases.reverify_evidence",
                          "schedule": float(env_int("UMBRA_REVERIFY_INTERVAL_SECONDS", 86400))},
    # Due and overdue case tasks: one reminder per task per day (deduplicated).
    "task-reminders": {"task": "cases.task_reminders",
                       "schedule": float(env_int("UMBRA_TASK_REMINDER_INTERVAL_SECONDS", 3600))},
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("REDIS_CACHE_URL", os.environ.get("REDIS_URL", "redis://redis:6379/1")),
    }
}

# --- Logging (NFR-OBS-01) -------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_id": {"()": "apps.common.logging.RequestIdFilter"},
        "scrub": {"()": "apps.common.logging.SecretScrubFilter"},
    },
    "formatters": {"json": {"()": "apps.common.logging.JsonFormatter"}},
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
            "filters": ["request_id", "scrub"],
        }
    },
    "root": {"handlers": ["console"], "level": os.environ.get("UMBRA_LOG_LEVEL", "INFO")},
    "loggers": {"django.request": {"level": "WARNING"}, "django.server": {"level": "WARNING"},
                "fontTools": {"level": "WARNING"}, "weasyprint": {"level": "WARNING"}},
}

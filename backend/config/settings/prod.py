from .base import *  # noqa: F403
from .base import SECRET_KEY

if len(SECRET_KEY) < 50 or SECRET_KEY.startswith("change-me"):
    raise RuntimeError("DJANGO_SECRET_KEY must be a strong, non-default value in production")

DEBUG = False
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True

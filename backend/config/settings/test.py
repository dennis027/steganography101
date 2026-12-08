import os
import tempfile

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-secret-key-not-for-production-use-0123456789")
os.environ.setdefault("POSTGRES_PASSWORD", "umbra")
# Tests create and drop their own database, which needs the owner role.
os.environ["UMBRA_DB_ROLE"] = "owner"

from .base import *  # noqa: E402,F403
from .base import REST_FRAMEWORK  # noqa: E402

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # speed only; tests
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
UMBRA_STORE_ROOT = __import__("pathlib").Path(tempfile.mkdtemp(prefix="umbra-store-"))
UMBRA_TMP_ROOT = __import__("pathlib").Path(tempfile.mkdtemp(prefix="umbra-tmp-"))
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_RATES": {"login": "1000/min", "stego": "1000/min", "analysis": "1000/min",
                               "search": "1000/min", "batch": "1000/min"},
}

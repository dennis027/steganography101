"""Celery application.

Security rule (ADR-003): task arguments must never contain passwords or keys.
Tasks receive database IDs only.
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("umbra")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

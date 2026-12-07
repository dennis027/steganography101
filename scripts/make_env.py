"""Print a .env file based on .env.example with random secrets substituted."""

import secrets
from pathlib import Path

template = (Path(__file__).resolve().parent.parent / ".env.example").read_text()
pg = secrets.token_urlsafe(24)
rd = secrets.token_urlsafe(24)
out = (
    template.replace("change-me-generate-with-python-secrets-token-urlsafe-64", secrets.token_urlsafe(64))
    .replace("change-me-postgres-app", secrets.token_urlsafe(24))
    .replace("change-me-postgres", pg)
    .replace("change-me-redis", rd)
)
print(out, end="")

from __future__ import annotations

import json
from typing import Any

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Delete expired payload bytes, orphaned blobs and stale temporary files."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--dry-run", action="store_true", help="Count only; delete nothing.")

    def handle(self, *args: Any, **opts: Any) -> None:
        from apps.media_store.sweeper import sweep

        self.stdout.write(json.dumps(sweep(dry_run=opts["dry_run"]).as_dict()))

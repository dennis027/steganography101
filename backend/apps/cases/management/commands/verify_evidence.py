from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Re-hash every evidence original and compare it with its registered SHA-256."

    def handle(self, *args: Any, **options: Any) -> None:
        from apps.cases.integrity import reverify_all

        run = reverify_all()
        self.stdout.write(f"checked={run.checked} verified={run.verified} "
                          f"mismatched={len(run.mismatched)} restored={len(run.restored)}")
        for n in run.mismatched:
            self.stdout.write(self.style.ERROR(f"MISMATCH {n}"))

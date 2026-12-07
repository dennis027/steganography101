"""Create demo users, one per role. Passwords come from the environment or are generated."""

from __future__ import annotations

import os
import secrets

from django.core.management.base import BaseCommand

from apps.accounts.models import Role, User, UserRole

DEMO = [
    ("admin", "Ada Admin", [Role.ADMIN]),
    ("investigator", "Ivy Investigator", [Role.INVESTIGATOR]),
    ("operator", "Oscar Operator", [Role.OPERATOR]),
    ("auditor", "Aurora Auditor", [Role.AUDITOR]),
    ("analyst", "Sam Analyst", [Role.INVESTIGATOR, Role.OPERATOR]),
]


class Command(BaseCommand):
    help = "Create demo users (idempotent). Password from UMBRA_DEMO_PASSWORD or generated."

    def handle(self, *args, **options):  # type: ignore[no-untyped-def]
        password = os.environ.get("UMBRA_DEMO_PASSWORD") or secrets.token_urlsafe(12)
        created = []
        for username, name, roles in DEMO:
            user, was_created = User.objects.get_or_create(
                username=username, defaults={"full_name": name, "email": f"{username}@umbra.local"})
            if was_created:
                user.set_password(password)
                user.is_staff = Role.ADMIN in roles
                user.save()
                created.append(username)
            for role in roles:
                UserRole.objects.get_or_create(user=user, role=role)
        if created:
            self.stdout.write(f"Created users: {', '.join(created)}")
            if not os.environ.get("UMBRA_DEMO_PASSWORD"):
                self.stdout.write(f"Generated demo password: {password}")
        else:
            self.stdout.write("Demo users already exist")

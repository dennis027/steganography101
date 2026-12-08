"""Create the first administrator from the environment, once. Used by hosted deployments.

Reads UMBRA_ADMIN_USERNAME and UMBRA_ADMIN_PASSWORD (and optionally UMBRA_ADMIN_EMAIL). Does
nothing when either is unset or an active administrator already exists, so it is safe to run on
every start. The password must pass the configured validators and is never printed or logged.
"""

from __future__ import annotations

import os
from typing import Any

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Role, User, UserRole


class Command(BaseCommand):
    help = "Create the first administrator from UMBRA_ADMIN_USERNAME / UMBRA_ADMIN_PASSWORD (idempotent)."

    def handle(self, *args: Any, **options: Any) -> None:
        username = os.environ.get("UMBRA_ADMIN_USERNAME", "").strip()
        password = os.environ.get("UMBRA_ADMIN_PASSWORD", "")
        if not username or not password:
            self.stdout.write("bootstrap_admin: UMBRA_ADMIN_USERNAME/PASSWORD not set, skipping.")
            return
        if User.objects.filter(roles__role=Role.ADMIN, is_active=True).exists():
            self.stdout.write("bootstrap_admin: an administrator already exists, skipping.")
            return
        if User.objects.filter(username=username).exists():
            raise CommandError(f"User {username!r} exists but is not an active administrator; "
                               "fix it by hand.")
        user = User(username=username, full_name="Administrator",
                    email=os.environ.get("UMBRA_ADMIN_EMAIL", "").strip(), is_staff=True)
        try:
            validate_password(password, user)
        except ValidationError as exc:
            raise CommandError("UMBRA_ADMIN_PASSWORD is too weak: " + " ".join(exc.messages)) from None
        with transaction.atomic():
            user.set_password(password)
            user.save()
            UserRole.objects.create(user=user, role=Role.ADMIN)
        self.stdout.write(f"bootstrap_admin: created administrator {username!r}.")

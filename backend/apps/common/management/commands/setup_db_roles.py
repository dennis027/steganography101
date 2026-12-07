"""Create or update the least-privilege runtime database role (Phase 12).

Run as the database owner, after ``migrate``. The runtime role (``UMBRA_DB_APP_USER``):

* can log in, but is not a superuser and cannot create roles or databases;
* owns nothing, so it cannot ALTER, DROP or add triggers: it cannot remove the append-only
  triggers on its own;
* has SELECT/INSERT/UPDATE/DELETE on application tables, except the **append-only** tables
  (audit log, chain of custody), where it has SELECT and INSERT only. Append-only therefore
  holds even if the triggers were dropped, unless someone holds the owner credentials;
* can only read ``django_migrations``, so schema changes need the owner.

The command is idempotent, and it also sets default privileges so that tables created by
later migrations are covered. The password is sent as a quoted literal through a raw cursor,
never through Django's query logging.
"""

from __future__ import annotations

import os
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

APPEND_ONLY_TABLES = ["audit_auditlogentry", "cases_custodyevent"]
READ_ONLY_TABLES = ["django_migrations"]


class Command(BaseCommand):
    help = "Create/update the least-privilege runtime DB role from UMBRA_DB_APP_USER/PASSWORD."

    def handle(self, *args: Any, **opts: Any) -> None:
        from psycopg import sql

        role = os.environ.get("UMBRA_DB_APP_USER", "")
        password = os.environ.get("UMBRA_DB_APP_PASSWORD", "")
        if not role:
            self.stdout.write("UMBRA_DB_APP_USER not set; the application connects as the owner.")
            return
        if len(password) < 16:
            raise CommandError("UMBRA_DB_APP_PASSWORD must be set (at least 16 characters).")
        if role == connection.settings_dict["USER"]:
            raise CommandError("The runtime role must differ from the owner role.")

        r = sql.Identifier(role)
        db = sql.Identifier(connection.settings_dict["NAME"])
        with transaction.atomic():
            raw = connection.connection.cursor()  # type: ignore[union-attr]
            raw.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [role])
            verb = "ALTER ROLE {} WITH" if raw.fetchone() else "CREATE ROLE {}"
            raw.execute(sql.SQL(verb + " LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION"
                                " NOBYPASSRLS PASSWORD {}").format(r, sql.Literal(password)))
            statements = [
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, r),
                sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(r),
                sql.SQL("REVOKE CREATE ON SCHEMA public FROM {}").format(r),
                sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public "
                        "TO {}").format(r),
                sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(r),
                sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, "
                        "DELETE ON TABLES TO {}").format(r),
                sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON "
                        "SEQUENCES TO {}").format(r),
            ]
            for t in APPEND_ONLY_TABLES:
                statements.append(sql.SQL("REVOKE UPDATE, DELETE, TRUNCATE ON {} FROM {}")
                                  .format(sql.Identifier(t), r))
            for t in READ_ONLY_TABLES:
                statements.append(sql.SQL("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON {} FROM {}")
                                  .format(sql.Identifier(t), r))
            for s in statements:
                raw.execute(s)
        self.stdout.write(f"Runtime role {role!r} ready: append-only on "
                          f"{', '.join(APPEND_ONLY_TABLES)}.")

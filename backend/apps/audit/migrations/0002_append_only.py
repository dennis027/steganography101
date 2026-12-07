"""Database-level append-only protection for the audit log (threat model #22)."""

from django.db import migrations

FORWARD = """
CREATE OR REPLACE FUNCTION umbra_reject_mutation() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'append-only table: % is not permitted on %', TG_OP, TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_append_only
BEFORE UPDATE OR DELETE ON audit_auditlogentry
FOR EACH ROW EXECUTE FUNCTION umbra_reject_mutation();

CREATE TRIGGER audit_no_truncate
BEFORE TRUNCATE ON audit_auditlogentry
FOR EACH STATEMENT EXECUTE FUNCTION umbra_reject_mutation();
"""

REVERSE = """
DROP TRIGGER IF EXISTS audit_append_only ON audit_auditlogentry;
DROP TRIGGER IF EXISTS audit_no_truncate ON audit_auditlogentry;
"""


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]

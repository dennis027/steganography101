"""Database-level append-only protection for the chain of custody (database design §2.8)."""

from django.db import migrations

FORWARD = """
CREATE TRIGGER custody_append_only
BEFORE UPDATE OR DELETE ON cases_custodyevent
FOR EACH ROW EXECUTE FUNCTION umbra_reject_mutation();

CREATE TRIGGER custody_no_truncate
BEFORE TRUNCATE ON cases_custodyevent
FOR EACH STATEMENT EXECUTE FUNCTION umbra_reject_mutation();
"""

REVERSE = """
DROP TRIGGER IF EXISTS custody_append_only ON cases_custodyevent;
DROP TRIGGER IF EXISTS custody_no_truncate ON cases_custodyevent;
"""


class Migration(migrations.Migration):
    dependencies = [("cases", "0002_initial"), ("audit", "0002_append_only")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]

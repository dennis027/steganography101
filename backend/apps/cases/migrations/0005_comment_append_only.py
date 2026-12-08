"""Case comments are append-only, like the chain of custody."""

from django.db import migrations

FORWARD = """
CREATE TRIGGER casecomment_append_only
BEFORE UPDATE OR DELETE ON cases_casecomment
FOR EACH ROW EXECUTE FUNCTION umbra_reject_mutation();

CREATE TRIGGER casecomment_no_truncate
BEFORE TRUNCATE ON cases_casecomment
FOR EACH STATEMENT EXECUTE FUNCTION umbra_reject_mutation();
"""

REVERSE = """
DROP TRIGGER IF EXISTS casecomment_append_only ON cases_casecomment;
DROP TRIGGER IF EXISTS casecomment_no_truncate ON cases_casecomment;
"""


class Migration(migrations.Migration):
    dependencies = [("cases", "0004_casecomment_casetask")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]

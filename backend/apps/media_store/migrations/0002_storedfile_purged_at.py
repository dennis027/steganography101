from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("media_store", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="storedfile",
            name="purged_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]

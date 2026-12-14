# ARC.40: the closure cache generation as a column of the vendor.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("vendors", "0042_vendor_session_policy"),
    ]

    operations = [
        migrations.AddField(
            model_name="vendor",
            name="closure_generation",
            field=models.PositiveBigIntegerField(default=0, editable=False),
        ),
    ]

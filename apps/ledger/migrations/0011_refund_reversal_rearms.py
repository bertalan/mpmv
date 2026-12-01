"""PAY.9: count the staff re-arms of a stale transfer reversal; each one gives the retry a new
provider idempotency key."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ledger", "0010_refund_reversal_progress"),
    ]

    operations = [
        migrations.AddField(
            model_name="refund",
            name="reversal_rearms",
            field=models.PositiveSmallIntegerField(default=0),
        ),
    ]

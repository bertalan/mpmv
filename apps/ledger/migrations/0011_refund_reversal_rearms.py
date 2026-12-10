"""PAY.9: count the staff re-arms of a stale transfer reversal (each one gives the retry a new
provider idempotency key), and stamp the latest provider call, which a resolution waits for."""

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
        migrations.AddField(
            model_name="refund",
            name="reversal_last_call_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        # A refund already pending: its latest call is at least as late as its first one.
        migrations.RunSQL(
            "UPDATE ledger_refund SET reversal_last_call_at = reversal_call_started_at "
            "WHERE reversal_pending AND reversal_last_call_at IS NULL",
            migrations.RunSQL.noop,
        ),
    ]

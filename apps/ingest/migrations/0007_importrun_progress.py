from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ingest", "0006_review_one_open_per_product_kind")]

    operations = [
        migrations.AddField(
            model_name="importrun",
            name="progress",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text="What a job has finished so far, so a retry resumes where it stopped.",
            ),
        ),
    ]

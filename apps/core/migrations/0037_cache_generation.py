# ARC.40: cache generations shared by every process.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0035_platformoperator_business_time_zone"),
    ]

    operations = [
        migrations.CreateModel(
            name="CacheGeneration",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("name", models.CharField(max_length=100, unique=True)),
                ("value", models.PositiveBigIntegerField(default=0)),
            ],
        ),
    ]

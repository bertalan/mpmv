"""Give the configuration role the passkey-window permission (CORE.18, D-32).

Owner decision 2026-12-01: the Configuration role holds `core.elevate`, so the only role that may
edit the configuration pages can pass their step-up. Runs the same idempotent sync as
the seed; membership is never touched.
"""

from django.db import migrations

from apps.manager.role_groups import sync_role_groups


def sync(apps, schema_editor):  # type: ignore[no-untyped-def]
    sync_role_groups(
        apps.get_model("auth", "Group"),
        apps.get_model("auth", "Permission"),
        apps.get_model("contenttypes", "ContentType"),
        apps.get_model,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("manager", "0007_rename_catalogue_group"),
    ]
    operations = [migrations.RunPython(sync, migrations.RunPython.noop)]

"""Event moderators translate events in the admin (EVT.19, owner decision D-49, 2026-11-30).

The role seed runs once (`EditorRoleSeed`), so a database that already holds the "Event
moderators" group does not get the new `translate` flag from `sync_editor_roles`. This step adds
`wagtail_localize.submit_translation` to that group, once, and only if the group and the
permission exist. The image permissions are not touched. Reverse removes exactly that
permission. Names are written out: a migration does not follow later edits of `roles.py`.
"""

from typing import Any

from django.db import migrations

GROUP = "Event moderators"


def _rows(apps: Any) -> tuple[Any, Any]:
    group = apps.get_model("auth", "Group").objects.filter(name=GROUP).first()
    permission = (
        apps.get_model("auth", "Permission")
        .objects.filter(content_type__app_label="wagtail_localize", codename="submit_translation")
        .first()
    )
    return group, permission


def grant(apps: Any, schema_editor: Any) -> None:
    group, permission = _rows(apps)
    if group is not None and permission is not None:
        group.permissions.add(permission)


def revoke(apps: Any, schema_editor: Any) -> None:
    group, permission = _rows(apps)
    if group is not None and permission is not None:
        group.permissions.remove(permission)


class Migration(migrations.Migration):
    dependencies = [
        ("cms", "0031_commission_terms_block"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("wagtail_localize", "0001_initial"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [migrations.RunPython(grant, revoke)]

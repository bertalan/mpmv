"""Page editors update the translations of events (owner decision, 8 Dec 2026).

wagtail-localize 1.15 lets a user "Update translations" only if they can edit the source page.
The "Page editors" role (`apps.cms.roles`) now holds `change_page` (and nothing else) on every
language's event index; events inherit it. New event indexes are covered by the role signal and
a fresh database by `sync_editor_roles`. This step covers a database whose role was seeded
before: it adds the grant on the event indexes that exist now, once, and only if the group
still exists. The event index is found by its content type, so cms does not depend on events.
Reverse removes exactly that grant. Names are written out: a migration does not follow later
edits of `roles.py`.
"""

from typing import Any

from django.db import migrations

GROUP = "Page editors"


def _rows(apps: Any) -> tuple[Any, Any, Any]:
    group = apps.get_model("auth", "Group").objects.filter(name=GROUP).first()
    permission = (
        apps.get_model("auth", "Permission")
        .objects.filter(content_type__app_label="wagtailcore", codename="change_page")
        .first()
    )
    pages = apps.get_model("wagtailcore", "Page").objects.filter(
        content_type__app_label="events", content_type__model="eventindexpage"
    )
    return group, permission, pages


def grant(apps: Any, schema_editor: Any) -> None:
    group, permission, pages = _rows(apps)
    if group is None or permission is None:
        return
    grants = apps.get_model("wagtailcore", "GroupPagePermission")
    for page in pages:
        grants.objects.get_or_create(group=group, page=page, permission=permission)


def revoke(apps: Any, schema_editor: Any) -> None:
    group, permission, pages = _rows(apps)
    if group is None or permission is None:
        return
    apps.get_model("wagtailcore", "GroupPagePermission").objects.filter(
        group=group, permission=permission, page__in=pages
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("cms", "0029_card_images"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("wagtailcore", "0098_apitoken"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [migrations.RunPython(grant, revoke)]

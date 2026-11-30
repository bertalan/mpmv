"""CORE.21: the site editor role group, and its page grant on the page tree root.

The grant is `change_page` only (no add, publish, delete or lock) on the root of the Wagtail tree,
which inherits downwards; `apps.manager.site_editor` refuses every page but the home pages and
the unlisted ones. Names are written out here on purpose: a migration does not follow `roles.py`.
"""

from django.db import migrations

from apps.manager.role_groups import sync_role_groups

GROUP = "Platform: site editor"


def seed(apps, schema_editor):  # type: ignore[no-untyped-def]
    group_model = apps.get_model("auth", "Group")
    permission_model = apps.get_model("auth", "Permission")
    sync_role_groups(
        group_model,
        permission_model,
        apps.get_model("contenttypes", "ContentType"),
        apps.get_model,
    )
    root = apps.get_model("wagtailcore", "Page").objects.filter(depth=1).first()
    change = permission_model.objects.filter(
        content_type__app_label="wagtailcore", codename="change_page"
    ).first()
    if root is not None and change is not None:
        apps.get_model("wagtailcore", "GroupPagePermission").objects.get_or_create(
            group=group_model.objects.get(name=GROUP), page=root, permission=change
        )


class Migration(migrations.Migration):
    dependencies = [
        ("manager", "0007_rename_catalogue_group"),
        ("wagtailcore", "0098_apitoken"),
    ]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

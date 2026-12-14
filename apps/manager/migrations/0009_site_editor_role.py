"""CORE.21: the site editor role group, and its page grant on the page tree root.

The grant is `change_page` only (no add, publish, delete or lock) on the root of the Wagtail tree,
which inherits downwards; `apps.manager.site_editor` refuses every page but the home pages and
the generic content pages. Names are written out here on purpose: a migration does not follow
`roles.py`.
"""

from django.db import migrations

from apps.manager.role_groups import sync_role_groups
from apps.manager.site_editor_grant import GROUP, grant_site_editor_page_access


def seed(apps, schema_editor):  # type: ignore[no-untyped-def]
    group_model = apps.get_model("auth", "Group")
    permission_model = apps.get_model("auth", "Permission")
    sync_role_groups(
        group_model,
        permission_model,
        apps.get_model("contenttypes", "ContentType"),
        apps.get_model,
    )
    # A fresh or flushed database has no page tree or permission row yet: the grant is added at
    # `post_migrate` then (see `apps.manager.apps`). A tree with pages but no root raises.
    grant_site_editor_page_access(
        group_model,
        permission_model,
        apps.get_model("wagtailcore", "Page"),
        apps.get_model("wagtailcore", "GroupPagePermission"),
        apps.get_model("contenttypes", "ContentType"),
    )


def unseed(apps, schema_editor):  # type: ignore[no-untyped-def]
    """Remove the page grant; the role group itself belongs to the earlier role-sync step."""
    apps.get_model("wagtailcore", "GroupPagePermission").objects.filter(group__name=GROUP).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("manager", "0008_role_groups_config_elevate"),
        ("wagtailcore", "0098_apitoken"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]
    operations = [migrations.RunPython(seed, unseed)]

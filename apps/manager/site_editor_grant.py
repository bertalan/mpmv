"""The site editor's page grant on the page tree root (CORE.21), shared by migration
`0009_site_editor_role` and the `post_migrate` step.

A fresh or flushed database has no page tree yet (Wagtail's own data migration makes the root)
and no `change_page` permission row (Django makes it at `post_migrate`): that is not an error,
the grant waits and the next `post_migrate` adds it. Only an inconsistent tree raises: pages
exist but the root (depth 1) does not.
"""

from typing import Any

GROUP = "Platform: site editor"
CHANGE_PAGE = "change_page"


def grant_site_editor_page_access(
    group_model: Any,
    permission_model: Any,
    page_model: Any,
    grant_model: Any,
    content_type_model: Any,
) -> bool:
    """Give the site editor group `change_page` on the tree root; True once the grant exists.

    False means "not yet": no group, no tree or no permission row on this database. Raises
    RuntimeError when pages exist without a root, which no migration order explains.
    """
    root = page_model.objects.filter(depth=1).first()
    if root is None:
        if page_model.objects.exists():
            raise RuntimeError("CORE.21 seed: the page tree has pages but no root (depth 1)")
        return False
    group = group_model.objects.filter(name=GROUP).first()
    if group is None:
        return False
    content_type = content_type_model.objects.filter(app_label="wagtailcore", model="page").first()
    if content_type is None:
        return False
    permission = permission_model.objects.filter(
        content_type=content_type, codename=CHANGE_PAGE
    ).first()
    if permission is None:
        # Django's own step makes it at post_migrate, later than this data migration; make it
        # here with the name Django would give it, so that step finds it and changes nothing.
        permission = permission_model.objects.create(
            content_type=content_type, codename=CHANGE_PAGE, name="Can change page"
        )
    grant_model.objects.get_or_create(group=group, page=root, permission=permission)
    return True

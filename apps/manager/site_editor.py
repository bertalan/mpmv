"""What the site editor may open in the Wagtail admin (CORE.21).

Wagtail grants page permissions on a tree node and they inherit downwards, so the role's
`change_page` grant sits on the tree root (migration 0008) and this hook narrows it: a user whose
only page access is the site editor role may edit the home pages and the unlisted pages, and every
other page answers 403. Users who also hold a CMS editor role (CORE.8) or are superusers are not
narrowed: their own grants decide.
"""

from typing import Any

from django.core.exceptions import PermissionDenied
from wagtail import hooks

from apps.cms import roles as cms_roles

from . import roles
from .role_groups import user_roles


def may_edit_page(page: Any) -> bool:
    """The home page, or a standalone content page that is not in the menus (unlisted)."""
    from apps.cms.models import HomePage, StandardPage

    specific = page.specific
    if isinstance(specific, HomePage):
        return True
    return isinstance(specific, StandardPage) and not specific.show_in_menus


def is_narrowed(user: Any) -> bool:
    """A site editor with no other page access: not a superuser, no CMS editor role."""
    if getattr(user, "is_superuser", False) or roles.SITE_EDITOR not in user_roles(user):
        return False
    return not user.groups.filter(name__in=cms_roles.ROLE_NAMES).exists()


@hooks.register("before_edit_page")  # type: ignore[untyped-decorator]
def refuse_pages_outside_the_site_editor_scope(request: Any, page: Any) -> None:
    if is_narrowed(request.user) and not may_edit_page(page):
        raise PermissionDenied("The site editor role edits the home page and unlisted pages only.")

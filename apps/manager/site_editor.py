"""What the site editor may open in the Wagtail admin (CORE.21).

Wagtail grants page permissions on a tree node and they inherit downwards, so the role's
`change_page` grant sits on the tree root (migration `0009_site_editor_role`) and this hook
narrows it. A user whose only page grant is the site editor's own may edit the home pages and
the generic content pages no other role owns (StandardPage under home or standard pages only).
Every other page is refused: Wagtail turns the hook's PermissionDenied into a redirect with a
message. A superuser, or a user whose other group carries its own page grant, is not narrowed:
that grant decides.
"""

from typing import Any

from django.core.exceptions import PermissionDenied
from wagtail import hooks
from wagtail.models import GroupPagePermission

from apps.cms.page_permissions import register_narrower

from . import roles
from .role_groups import user_roles

HOME = "HomePage"
STANDARD = "StandardPage"
# Every other page type belongs to another role: legal and terms pages (CMP.24 approval), events,
# blog and news, vendor pages, forms. Help entries are snippets, not pages.


def kind_may_be_edited(kind: str, ancestor_kinds: tuple[str, ...] = ()) -> bool:
    """Pure rule: the home page, or a StandardPage that sits only under home/standard pages.

    It looks at the page type and its ancestor section, never at `show_in_menus`, so ticking
    that box does not move a page between roles (lane-a decision, #1204).
    """
    if kind == HOME:
        return True
    return (
        kind == STANDARD
        and HOME in ancestor_kinds
        and all(k in (HOME, STANDARD) for k in ancestor_kinds)
    )


def may_edit_page(page: Any) -> bool:
    """Apply `kind_may_be_edited` to a page and its ancestors (type names, no menu flag)."""
    kinds = tuple(
        ancestor.specific_class.__name__ for ancestor in page.get_ancestors().filter(depth__gt=1)
    )
    return kind_may_be_edited(page.specific_class.__name__, kinds)


def is_narrowed(user: Any) -> bool:
    """A site editor whose only page grant is the site editor's own: not a superuser, and no
    other group (CMS editor role, vendor or staff group) carries a page-permission grant."""
    if getattr(user, "is_superuser", False) or roles.SITE_EDITOR not in user_roles(user):
        return False
    other_grants = GroupPagePermission.objects.filter(group__user=user).exclude(
        group__name=roles.role(roles.SITE_EDITOR).group
    )
    return not other_grants.exists()


def narrow_page_permissions(user: Any, page: Any, action: str) -> bool:
    """The `cms` page-permission seam: for a narrowed site editor every page action (edit, move,
    copy, publish, lock, revision and draft reads, convert alias, the localize endpoints: all of
    them ask the tester) is refused outside the scope, and delete is refused everywhere."""
    if not is_narrowed(user):
        return True
    if action == "delete":
        return False
    return may_edit_page(page)


register_narrower("manager.site_editor", narrow_page_permissions)


# Belt and braces: the tester above already refuses these, the hooks refuse before the view runs.
@hooks.register("before_copy_page")  # type: ignore[untyped-decorator]
@hooks.register("before_edit_page")  # type: ignore[untyped-decorator]
def refuse_pages_outside_the_site_editor_scope(request: Any, page: Any) -> None:
    if is_narrowed(request.user) and not may_edit_page(page):
        raise PermissionDenied(
            "The site editor role edits the home page and generic content pages only."
        )


@hooks.register("before_convert_alias_page")  # type: ignore[untyped-decorator]
def refuse_alias_conversion(request: Any, page: Any) -> None:
    """Converting an alias needs only `can_edit`, so the tester lets it through on a page in
    scope: the site editor edits and does nothing else, so it never converts an alias."""
    if is_narrowed(request.user):
        raise PermissionDenied("The site editor role does not convert aliases.")

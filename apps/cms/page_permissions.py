"""A seam for narrowing the Wagtail page permission tester (CORE.21).

Wagtail asks `page.permissions_for_user(user)` for a tester before every page action, but only some
admin views also run a `before_*` hook (convert alias, the wagtail-localize endpoints, preview,
revisions, history and usage run none). Another app that wants to narrow what a role may do
therefore registers a *narrower* here instead of a hook per view: `cms` owns the seam, the other
app registers from its own `ready()`, and `cms` never imports it (layer contract).

A narrower is `(user, page, action) -> bool` and can only take permission away: it answers False
to refuse. It never grants, so Wagtail's own grants stay the ceiling. `action` is one of `ACTIONS`.
"""

from collections.abc import Callable
from typing import Any

from wagtail.models import Page, PagePermissionTester

# The tester methods narrowed, keyed by the action name a narrower sees. `view_revisions` also
# covers the draft readers (revision view and compare); preview, history and usage ask `edit`.
ACTIONS: dict[str, str] = {
    "edit": "can_edit",
    "delete": "can_delete",
    "publish": "can_publish",
    "unpublish": "can_unpublish",
    "unschedule": "can_unschedule",
    "move": "can_move",
    "copy": "can_copy",
    "lock": "can_lock",
    "unlock": "can_unlock",
    "reorder_children": "can_reorder_children",
    "submit_for_moderation": "can_submit_for_moderation",
    "view_revisions": "can_view_revisions",
}

Narrower = Callable[[Any, Any, str], bool]
_narrowers: dict[str, Narrower] = {}


def register_narrower(key: str, narrower: Narrower) -> None:
    """Register a narrower under a unique key (re-registering the same key replaces it)."""
    _narrowers[key] = narrower


def _allowed(user: Any, page: Any, action: str) -> bool:
    return all(narrower(user, page, action) for narrower in _narrowers.values())


def _narrow(action: str, method: str) -> Callable[..., bool]:
    original = getattr(PagePermissionTester, method)

    def narrowed(self: PagePermissionTester, *args: Any, **kwargs: Any) -> bool:
        return bool(original(self, *args, **kwargs)) and _allowed(self.user, self.page, action)

    narrowed.__name__ = method
    return narrowed


class NarrowedPagePermissionTester(PagePermissionTester):  # type: ignore[misc]  # untyped base
    """Wagtail's tester with every narrower consulted on the actions in `ACTIONS`."""


for _action, _method in ACTIONS.items():
    setattr(NarrowedPagePermissionTester, _method, _narrow(_action, _method))


def _permissions_for_user(self: Page, user: Any) -> PagePermissionTester:
    """Same cast rule as Wagtail's `Page.permissions_for_user`, with the narrowed tester."""
    specific_class = self.specific_class
    if (
        specific_class
        and specific_class.permissions_for_user != type(self).permissions_for_user
        and not isinstance(self, specific_class)
    ):
        return self.specific_deferred.permissions_for_user(user)
    return NarrowedPagePermissionTester(user, self)


def install() -> None:
    """Make every page hand out the narrowed tester (idempotent; called from `CmsConfig.ready`)."""
    Page.permissions_for_user = _permissions_for_user

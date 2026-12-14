"""Editor roles of the Wagtail admin (CORE.8, owner decision Q-58): pure data, no ORM.

Each role is a group limited to its part of the page tree. They replace Wagtail's default
"Editors" and "Moderators" groups, which migration `cms/0013_editor_roles` removes. Wagtail
page permissions are granted on a tree node and inherit downwards, so a role is bound to the
page types whose nodes it may change: the blog index (and with it every post), each legal
page, the event indexes (and with them every event), and the standalone content pages. The
home page is deliberately in no role: a grant on it would reach the whole tree.

Editing and publishing are separate roles (lane-a decision on CORE.8): the editor roles can add,
change and lock but never publish, so their work goes through moderation; the publisher roles
hold `publish_page` (and approval of the default workflow task) on the same nodes. Only staff
assign a publisher role: the migration puts nobody in it. Wagtail has no separate unpublish
permission, so a publisher can also take down pages of its part.

`apps.cms.editor_roles` turns this data into groups and grants once per role (an
`EditorRoleSeed` marker): the platform owner narrows a role later in the staff admin and a
deploy never reverts it (CORE.18 adds the drift check for the platform roles).

The Wagtail admin menu is limited to CMS entries: `ADMIN_MENU_ALLOWED` lists the top-level
items that may appear, whoever the user is. Commerce lives in the Manager (CORE.17).
"""

from dataclasses import dataclass

# Wagtail page permission codenames (wagtailcore.Page).
ADD = "add_page"
CHANGE = "change_page"
PUBLISH = "publish_page"
LOCK = "lock_page"
UNLOCK = "unlock_page"

PAGE_EDITORS = "Page editors"
BLOG_EDITORS = "Blog editors"
LEGAL_EDITORS = "Legal page editors"
PAGE_PUBLISHERS = "Page publishers"
BLOG_PUBLISHERS = "Blog publishers"
LEGAL_PUBLISHERS = "Legal page publishers"
SNIPPET_EDITORS = "Snippet editors"
SNIPPET_PUBLISHERS = "Snippet publishers"
EVENT_MODERATORS = "Event moderators"  # also the group of the "Event review" workflow (EVT.3)

# Wagtail's default groups, removed by the data migration.
DEFAULT_EDITORS = "Editors"
DEFAULT_MODERATORS = "Moderators"


PAGE_EDITOR_MODELS = (
    "cms.StandardPage",
    "cms.TermLandingPage",
    "cms.VendorLandingPage",
    "cms.VendorRecruitmentPage",
)


@dataclass(frozen=True)
class EditorRole:
    name: str
    page_models: tuple[str, ...]  # "app_label.ModelName": the tree nodes the role works on
    page_permissions: tuple[str, ...]
    model_permissions: tuple[str, ...] = ()  # "app_label.codename" (snippets)
    images: bool = True  # choose and upload images, translate pages
    translate: bool = False  # translate pages without images (EVT.19); `images` implies it
    # Narrower grants on other tree nodes: ("app_label.ModelName", (codenames,)). Used when the
    # role needs only part of `page_permissions` there (owner decision, 8 Dec 2026: Page editors
    # update event translations, which wagtail-localize 1.15 allows only with `change_page`).
    extra_page_grants: tuple[tuple[str, tuple[str, ...]], ...] = ()


ROLES: tuple[EditorRole, ...] = (
    EditorRole(
        name=PAGE_EDITORS,
        page_models=PAGE_EDITOR_MODELS,
        page_permissions=(CHANGE, LOCK, UNLOCK),
        # `change_page` only on every language's event index (inherited by its events): no
        # publish, lock or delete. Publishing an event stays with the event review workflow.
        extra_page_grants=(("events.EventIndexPage", (CHANGE,)),),
    ),
    EditorRole(
        name=BLOG_EDITORS,
        page_models=("cms.BlogIndexPage",),
        page_permissions=(ADD, CHANGE, LOCK, UNLOCK),
        model_permissions=(
            "cms.add_blogauthor",
            "cms.change_blogauthor",
            "cms.delete_blogauthor",
            "cms.view_blogauthor",
        ),
    ),
    EditorRole(
        name=LEGAL_EDITORS,
        page_models=("cms.LegalPage",),
        page_permissions=(CHANGE, LOCK, UNLOCK),
    ),
    EditorRole(
        name=PAGE_PUBLISHERS,
        page_models=PAGE_EDITOR_MODELS,
        page_permissions=(CHANGE, PUBLISH, LOCK, UNLOCK),
        images=False,
    ),
    EditorRole(
        name=BLOG_PUBLISHERS,
        page_models=("cms.BlogIndexPage",),
        page_permissions=(CHANGE, PUBLISH, LOCK, UNLOCK),
        images=False,
    ),
    EditorRole(
        name=LEGAL_PUBLISHERS,
        page_models=("cms.LegalPage",),
        page_permissions=(CHANGE, PUBLISH, LOCK, UNLOCK),
        images=False,
    ),
    EditorRole(
        name=SNIPPET_EDITORS,
        page_models=(),
        page_permissions=(),
        model_permissions=(
            "cms.add_contentsnippet",
            "cms.change_contentsnippet",
            "cms.delete_contentsnippet",
            "cms.view_contentsnippet",
            "cms.lock_contentsnippet",
            "cms.unlock_contentsnippet",
        ),
    ),
    EditorRole(
        name=SNIPPET_PUBLISHERS,
        page_models=(),
        page_permissions=(),
        model_permissions=(
            "cms.change_contentsnippet",
            "cms.view_contentsnippet",
            "cms.publish_contentsnippet",
            "cms.lock_contentsnippet",
            "cms.unlock_contentsnippet",
        ),
        images=False,
    ),
    EditorRole(
        name=EVENT_MODERATORS,
        page_models=("events.EventIndexPage",),
        page_permissions=(CHANGE, PUBLISH),
        images=False,
        translate=True,  # EVT.19: translates events in the admin, still no image upload
    ),
)

ROLE_NAMES: tuple[str, ...] = tuple(role.name for role in ROLES)

# What a member of Wagtail's default group becomes (the migration moves the users): the three
# edit-only content roles for both. Nobody is moved to a publisher role or to the event
# moderators: those are explicit grants by staff.
PUBLISHER_ROLES: tuple[str, ...] = (PAGE_PUBLISHERS, BLOG_PUBLISHERS, LEGAL_PUBLISHERS)
CONTENT_ROLES: tuple[str, ...] = (PAGE_EDITORS, BLOG_EDITORS, LEGAL_EDITORS)
DEFAULT_GROUP_SUCCESSORS: dict[str, tuple[str, ...]] = {
    DEFAULT_EDITORS: CONTENT_ROLES,
    DEFAULT_MODERATORS: CONTENT_ROLES,
}

# Page models whose nodes a role is bound to, for the creation signal.
ROLE_PAGE_MODELS: tuple[str, ...] = tuple(
    sorted(
        {label for role in ROLES for label in role.page_models}
        | {label for role in ROLES for label, _codenames in role.extra_page_grants}
    )
)

# Top-level Wagtail admin menu items allowed (by `MenuItem.name`). No vendor, product, order,
# rate or payout item: staff do that work in the Manager (CORE.17).
ADMIN_MENU_ALLOWED: frozenset[str] = frozenset(
    {
        "explorer",
        "images",
        "navigation",
        "blog-authors",
        "content-snippets",
        "help-texts",
        "reports",
        "settings",
        "help",
        "events",
        "forms",  # the stored submissions of form pages (CMS.13)
        "images-to-classify",
    }
)

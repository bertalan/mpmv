"""CORE.21 (lane-a access review of #1204): every Wagtail page action asks the narrowed tester.

A parametric matrix through the real admin views: each action against a page the site editor may
edit (a draft StandardPage) and one it may not (a LegalPage, which another role owns). A refused
action answers 302 or 403 and leaves the page as it was; a superuser and a user whose other group
carries its own page grant are not narrowed.
"""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.test import Client
from django.urls import reverse
from wagtail.models import GroupPagePermission, Locale, Page
from wagtail_localize.models import StringTranslation, TranslationSource

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.cms.services import translate_page
from apps.cms.tests import factories as cms_factories
from apps.cms.tests.factories import StandardPageFactory
from apps.manager import roles

pytestmark = pytest.mark.django_db

REFUSED = (302, 403)


def _with_role(key: str) -> User:
    user = UserFactory.create(staff=True)
    user.groups.add(Group.objects.get(name=roles.role(key).group))
    return User.objects.get(pk=user.pk)


def _client(user: User) -> Client:
    client = Client()
    verified_login(client, user)
    return client


def _state(page: Page) -> tuple[Any, ...]:
    fresh = Page.objects.filter(pk=page.pk).first()
    if fresh is None:
        return ("deleted",)
    return (
        fresh.title,
        fresh.slug,
        fresh.live,
        fresh.alias_of_id,
        fresh.locked,
        fresh.path,
        fresh.revisions.count(),
    )


@dataclass(frozen=True)
class Action:
    name: str
    method: str
    url: Callable[[Page], str]
    data: Callable[[Page], dict[str, Any]] = lambda page: {}
    # The editor may do it on a page in scope (a read of a draft, an edit): the rest is refused.
    in_scope_ok: bool = False
    # Posting a page form needs the whole StreamField form: not driven in scope.
    in_scope_skip: bool = False


def _rev_pk(page: Page) -> int:
    revision = page.get_latest_revision() or page.save_revision()
    return int(revision.pk)


ACTIONS = [
    Action("edit", "get", lambda p: f"/admin/pages/{p.pk}/edit/", in_scope_ok=True),
    Action(
        "edit_post",
        "post",
        lambda p: f"/admin/pages/{p.pk}/edit/",
        lambda p: {"title": "Changed", "slug": p.slug},
        in_scope_skip=True,
    ),
    Action("delete", "post", lambda p: f"/admin/pages/{p.pk}/delete/"),
    Action(
        "bulk_delete",
        "post",
        lambda p: f"/admin/bulk/wagtailcore/page/delete/?id={p.pk}&childOf={p.get_parent().pk}",
    ),
    Action("unpublish", "post", lambda p: f"/admin/pages/{p.pk}/unpublish/"),
    Action(
        "bulk_unpublish",
        "post",
        lambda p: f"/admin/bulk/wagtailcore/page/unpublish/?id={p.pk}&childOf={p.get_parent().pk}",
    ),
    Action("publish_bulk_move", "post", lambda p: f"/admin/pages/{p.pk}/move/{p.pk}/confirm/"),
    Action(
        "copy",
        "post",
        lambda p: f"/admin/pages/{p.pk}/copy/",
        lambda p: {
            "new_title": "Copy",
            "new_slug": "copy-x",
            "new_parent_page": p.get_parent().pk,
        },
    ),
    Action("lock", "post", lambda p: f"/admin/pages/{p.pk}/lock/"),
    Action(
        "revert",
        "post",
        lambda p: f"/admin/pages/{p.pk}/revisions/{_rev_pk(p)}/revert/",
        lambda p: {"title": "Reverted"},
        in_scope_skip=True,
    ),
    Action("preview", "get", lambda p: f"/admin/pages/{p.pk}/edit/preview/", in_scope_ok=True),
    Action(
        "revision_view",
        "get",
        lambda p: f"/admin/pages/{p.pk}/revisions/{_rev_pk(p)}/view/",
        in_scope_ok=True,
    ),
    Action(
        "revision_compare",
        "get",
        lambda p: f"/admin/pages/{p.pk}/revisions/compare/live...{_rev_pk(p)}/",
        in_scope_ok=True,
    ),
    Action("history", "get", lambda p: f"/admin/pages/{p.pk}/history/", in_scope_ok=True),
    Action("usage", "get", lambda p: f"/admin/pages/{p.pk}/usage/", in_scope_ok=True),
]


def _in_scope(live: bool) -> Page:
    page = StandardPageFactory.create(live=live)
    page.save_revision()
    return page


def _out_of_scope(live: bool) -> Page:
    page = cms_factories.LegalPageFactory.create(live=live)
    page.save_revision()
    return page


def _status(client: Client, action: Action, page: Page) -> int:
    return int(getattr(client, action.method)(action.url(page), action.data(page)).status_code)


@pytest.mark.parametrize("live", [True, False], ids=["live", "draft"])
@pytest.mark.parametrize("action", ACTIONS, ids=lambda a: a.name)
def test_a_refused_page_answers_every_action_with_a_refusal_and_stays_as_it_was(
    action: Action, live: bool
) -> None:
    page = _out_of_scope(live)
    client = _client(_with_role(roles.SITE_EDITOR))
    before = _state(page)
    assert _status(client, action, page) in REFUSED
    assert _state(page) == before


@pytest.mark.parametrize("live", [True, False], ids=["live", "draft"])
@pytest.mark.parametrize(
    "action", [a for a in ACTIONS if not a.in_scope_skip], ids=lambda a: a.name
)
def test_a_page_in_scope_allows_edits_and_reads_but_never_the_other_actions(
    action: Action, live: bool
) -> None:
    page = _in_scope(live)
    client = _client(_with_role(roles.SITE_EDITOR))
    before = _state(page)
    status = _status(client, action, page)
    if action.in_scope_ok:
        assert status == 200
    else:
        assert status in REFUSED or status == 200  # 200: a form shown again with its error
        after = _state(page)
        assert after[:6] == before[:6], "a non-edit action must not change the page"


def test_a_draft_in_scope_is_never_deleted_single_or_bulk() -> None:
    client = _client(_with_role(roles.SITE_EDITOR))
    page = _in_scope(live=False)
    assert page.permissions_for_user(User.objects.get(pk=_with_role(roles.SITE_EDITOR).pk))
    for action in (a for a in ACTIONS if "delete" in a.name):
        assert _status(client, action, page) in REFUSED
        assert Page.objects.filter(pk=page.pk).exists()


def test_a_page_outside_a_home_section_is_not_in_scope() -> None:
    from apps.cms.models import StandardPage
    from apps.manager.site_editor import may_edit_page

    orphan = Page.get_first_root_node().add_child(
        instance=StandardPage(title="Orphan", slug=f"o-{secrets.token_hex(3)}")
    )
    assert not may_edit_page(orphan)
    assert _status(_client(_with_role(roles.SITE_EDITOR)), ACTIONS[0], orphan) in REFUSED


def test_an_alias_of_a_refused_page_cannot_be_converted_and_one_in_scope_cannot_either() -> None:
    client = _client(_with_role(roles.SITE_EDITOR))
    for source in (_out_of_scope(True), _in_scope(True)):
        alias = source.create_alias(update_slug=f"alias-{secrets.token_hex(3)}")
        response = client.post(f"/admin/pages/{alias.pk}/convert_alias/")
        assert response.status_code in REFUSED
        assert Page.objects.get(pk=alias.pk).alias_of_id == source.pk


def _translated(page: Page) -> Page:
    code = next(
        c for c in (lang for lang, _ in settings.LANGUAGES) if c != page.locale.language_code
    )
    Locale.objects.get_or_create(language_code=code)
    translate_page(page, [code])
    return page.get_translation(Locale.objects.get(language_code=code))


def test_the_localize_endpoints_refuse_a_translated_page_outside_the_scope() -> None:
    client = _client(_with_role(roles.SITE_EDITOR))
    legal = _out_of_scope(True)
    translation = _translated(legal)
    source = TranslationSource.get_or_create_from_instance(legal)[0]
    segment = source.stringsegment_set.first()
    assert segment is not None
    from wagtail_localize.models import Translation

    row = Translation.objects.get(source=source, target_locale=translation.locale)
    url = reverse("wagtail_localize:edit_string_translation", args=(row.pk, segment.pk))
    response = client.put(url, "value=HACKED", content_type="application/x-www-form-urlencoded")
    assert response.status_code in REFUSED
    assert not StringTranslation.objects.filter(data="HACKED").exists()
    alias_before = Page.objects.get(pk=translation.pk).alias_of_id
    response = client.post(reverse("wagtail_localize:convert_to_alias", args=(translation.pk,)))
    assert response.status_code in REFUSED
    assert Page.objects.get(pk=translation.pk).alias_of_id == alias_before


def test_a_user_with_two_groups_is_narrowed_until_another_group_carries_a_page_grant() -> None:
    editor = _with_role(roles.SITE_EDITOR)
    other = Group.objects.create(name=f"Other {secrets.token_hex(3)}")
    editor.groups.add(other)
    legal = _out_of_scope(False)
    delete = next(a for a in ACTIONS if a.name == "delete")
    client = _client(User.objects.get(pk=editor.pk))
    assert _status(client, delete, legal) in REFUSED
    assert Page.objects.filter(pk=legal.pk).exists()
    GroupPagePermission.objects.create(
        group=other,
        page=Page.get_first_root_node(),
        permission=Permission.objects.get(
            codename="delete_page", content_type__app_label="wagtailcore"
        ),
    )
    GroupPagePermission.objects.create(
        group=other,
        page=Page.get_first_root_node(),
        permission=Permission.objects.get(
            codename="publish_page", content_type__app_label="wagtailcore"
        ),
    )
    tester = legal.permissions_for_user(User.objects.get(pk=editor.pk))
    assert tester.can_delete(), "another group's page grant decides, the narrowing steps aside"


@pytest.mark.parametrize("action", [a for a in ACTIONS if a.in_scope_ok], ids=lambda a: a.name)
def test_a_superuser_is_not_narrowed_on_a_refused_page(action: Action) -> None:
    page = _out_of_scope(False)
    client = _client(UserFactory.create(superuser=True))
    assert _status(client, action, page) == 200


def test_a_superuser_can_delete_and_convert_an_alias_of_a_refused_page() -> None:
    client = _client(UserFactory.create(superuser=True))
    legal = _out_of_scope(False)
    alias = legal.create_alias(update_slug=f"alias-{secrets.token_hex(3)}")
    assert client.post(f"/admin/pages/{alias.pk}/convert_alias/").status_code == 302
    assert Page.objects.get(pk=alias.pk).alias_of_id is None
    assert client.post(f"/admin/pages/{legal.pk}/delete/").status_code == 302
    assert not Page.objects.filter(pk=legal.pk).exists()


def test_the_choosers_pick_existing_items_only_and_the_help_entry_chooser_is_refused() -> None:
    client = _client(_with_role(roles.SITE_EDITOR))
    assert client.get("/admin/images/chooser/").status_code == 200
    assert client.get("/admin/documents/chooser/").status_code == 200
    assert client.get("/admin/snippets/choose/cms/helpentry/").status_code in REFUSED
    for path in ("/admin/images/chooser/upload/", "/admin/documents/chooser/upload/"):
        assert client.post(path, {"title": "x"}).status_code in (302, 403, 404), path

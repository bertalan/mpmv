"""CORE.21 done-when: the site editor edits the home page and generic pages, nothing else."""

import importlib
from typing import Any

import pytest
from django.apps import apps
from django.contrib.auth.models import Group, Permission
from django.test import Client
from wagtail.models import GroupPagePermission, Page

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.cms.models import HomePage
from apps.cms.tests import factories as cms_factories
from apps.cms.tests.factories import StandardPageFactory
from apps.events.tests import factories as event_factories
from apps.manager import roles
from apps.manager.role_groups import role_drift
from apps.manager.site_editor import is_narrowed, kind_may_be_edited, may_edit_page

pytestmark = pytest.mark.django_db

REFUSED = (302, 403)  # Wagtail turns a hook's PermissionDenied into a redirect with a message
OTHER_ROLES = [key for key in roles.ROLE_KEYS if key != roles.SITE_EDITOR]


def _with_role(key: str) -> User:
    user = UserFactory.create(staff=True)
    user.groups.add(Group.objects.get(name=roles.role(key).group))
    return User.objects.get(pk=user.pk)


def _client(user: User) -> Client:
    client = Client()
    verified_login(client, user)
    return client


def _edit(client: Client, page: Page) -> int:
    return client.get(f"/admin/pages/{page.pk}/edit/").status_code


def _home() -> HomePage:
    home = HomePage.objects.first()
    assert home is not None
    return home  # type: ignore[no-any-return]  # the migration made the primary language's


def test_the_group_is_seeded_with_its_page_grant_and_no_drift() -> None:
    group = Group.objects.get(name="Platform: site editor")
    assert role_drift() == []
    grants = GroupPagePermission.objects.filter(group=group)
    assert {g.permission.codename for g in grants} == {"change_page"}
    assert {g.page.depth for g in grants} == {1}


def test_the_seed_migration_is_idempotent() -> None:
    migration = importlib.import_module("apps.manager.migrations.0009_site_editor_role")
    migration.seed(apps, None)
    migration.seed(apps, None)
    assert GroupPagePermission.objects.filter(group__name="Platform: site editor").count() == 1


def test_the_site_editor_opens_the_home_page_and_a_standard_page() -> None:
    client = _client(_with_role(roles.SITE_EDITOR))
    plain = StandardPageFactory.create(show_in_menus=False)
    assert _edit(client, _home()) == 200
    assert _edit(client, plain) == 200


@pytest.mark.parametrize("in_menus", [True, False])
def test_show_in_menus_does_not_change_the_result(in_menus: bool) -> None:
    page = StandardPageFactory.create(show_in_menus=in_menus)
    assert may_edit_page(page)
    assert _edit(_client(_with_role(roles.SITE_EDITOR)), page) == 200


OTHER_FACTORIES = [
    cms_factories.LegalPageFactory,
    cms_factories.BlogIndexPageFactory,
    cms_factories.TermLandingPageFactory,
    cms_factories.VendorLandingPageFactory,
    cms_factories.VendorRecruitmentPageFactory,
    cms_factories.FormPageFactory,
    event_factories.EventIndexPageFactory,
]


@pytest.mark.parametrize("factory_class", OTHER_FACTORIES, ids=lambda f: f._meta.model.__name__)
@pytest.mark.parametrize("in_menus", [True, False])
def test_the_site_editor_is_refused_every_other_page_type(
    factory_class: Any, in_menus: bool
) -> None:
    page = factory_class.create(show_in_menus=in_menus)
    assert not may_edit_page(page)
    assert _edit(_client(_with_role(roles.SITE_EDITOR)), page) in REFUSED


def test_blog_posts_and_events_are_refused_too() -> None:
    client = _client(_with_role(roles.SITE_EDITOR))
    post = cms_factories.BlogPostPageFactory.create(
        parent=cms_factories.BlogIndexPageFactory.create()
    )
    event = event_factories.EventPageFactory.create()
    for page in (post, event):
        assert _edit(client, page) in REFUSED


def test_the_rule_is_pure_and_decided_by_type_and_section() -> None:
    assert kind_may_be_edited("HomePage")
    assert kind_may_be_edited("StandardPage", ("HomePage",))
    assert kind_may_be_edited("StandardPage", ("HomePage", "StandardPage"))
    assert not kind_may_be_edited("StandardPage"), "no home ancestor: not under the home"
    assert not kind_may_be_edited("StandardPage", ("StandardPage",))
    assert not kind_may_be_edited("StandardPage", ("HomePage", "LegalPage"))
    assert not kind_may_be_edited("StandardPage", ("HomePage", "BlogIndexPage"))
    for kind in (
        "LegalPage",
        "TermLandingPage",
        "BlogIndexPage",
        "BlogPostPage",
        "EventPage",
        "EventIndexPage",
        "VendorLandingPage",
        "VendorRecruitmentPage",
        "FormPage",
    ):
        assert not kind_may_be_edited(kind, ("HomePage",))


def test_a_refused_edit_leaves_the_page_unchanged() -> None:
    legal = cms_factories.LegalPageFactory.create()
    client = _client(_with_role(roles.SITE_EDITOR))
    response = client.post(f"/admin/pages/{legal.pk}/edit/", {"title": "Changed"})
    assert response.status_code in REFUSED
    assert Page.objects.get(pk=legal.pk).title == legal.title


def test_the_site_editor_cannot_add_delete_or_publish() -> None:
    from wagtail.permission_policies.pages import PagePermissionPolicy  # noqa: F401

    user = _with_role(roles.SITE_EDITOR)
    page = Page.objects.get(pk=StandardPageFactory.create(show_in_menus=False).pk)
    tester = page.permissions_for_user(user)
    assert tester.can_edit()
    assert not tester.can_publish()
    assert not tester.can_delete()
    assert not tester.can_add_subpage()


def test_the_site_editor_has_no_snippet_and_no_manager_section() -> None:
    client = _client(_with_role(roles.SITE_EDITOR))
    assert client.get("/admin/snippets/cms/helpentry/").status_code != 200
    for path in ("/manager/platform/vendors/", "/manager/platform/finance/"):
        response = client.get(path)
        assert response.status_code in (403, 404), (path, response.status_code)


@pytest.mark.parametrize("key", OTHER_ROLES)
def test_no_other_role_gets_the_site_pages_row(key: str) -> None:
    assert not roles.allows("platform.site_pages", [key])


def test_a_superuser_and_a_cms_editor_are_not_narrowed() -> None:
    assert not is_narrowed(UserFactory.create(superuser=True))
    editor = _with_role(roles.SITE_EDITOR)
    # A group of its own: main's "Page editors" group carries page grants since cms 0030.
    other = Group.objects.create(name="Site editor test group")
    editor.groups.add(other)
    assert is_narrowed(User.objects.get(pk=editor.pk)), "a group without a page grant adds none"
    GroupPagePermission.objects.create(
        group=other,
        page=Page.get_first_root_node(),
        permission=Permission.objects.get(
            codename="change_page", content_type__app_label="wagtailcore"
        ),
    )
    assert not is_narrowed(User.objects.get(pk=editor.pk)), "another group's page grant decides"
    assert is_narrowed(_with_role(roles.SITE_EDITOR))


def test_the_predicate_accepts_the_home_page_and_plain_standard_pages() -> None:
    assert may_edit_page(_home())
    assert may_edit_page(StandardPageFactory.create(show_in_menus=False))
    assert may_edit_page(StandardPageFactory.create(show_in_menus=True))


def test_the_manager_landing_links_no_section_to_the_site_editor() -> None:
    body = _client(_with_role(roles.SITE_EDITOR)).get("/manager/platform/").content.decode()
    assert "/manager/platform/vendors/" not in body
    assert "/manager/platform/finance/" not in body


def _refused_page() -> Page:
    return cms_factories.LegalPageFactory.create()


@pytest.mark.parametrize("method", ["get", "post"])
def test_a_refused_page_cannot_be_reverted(method: str) -> None:
    page = _refused_page()
    revision = page.save_revision()
    client = _client(_with_role(roles.SITE_EDITOR))
    before = page.revisions.count()
    url = f"/admin/pages/{page.pk}/revisions/{revision.pk}/revert/"
    response = getattr(client, method)(url, {"title": "Reverted"})
    assert response.status_code in REFUSED
    assert page.revisions.count() == before


def test_the_site_editor_cannot_copy_move_delete_or_unpublish_a_page() -> None:
    client = _client(_with_role(roles.SITE_EDITOR))
    allowed = StandardPageFactory.create()
    target = StandardPageFactory.create()
    refused = _refused_page()
    total = Page.objects.count()
    for page in (allowed, refused):
        for url, data in (
            (
                f"/admin/pages/{page.pk}/copy/",
                {"new_title": "Copy", "new_slug": "copy-x", "new_parent_page": target.pk},
            ),
            (f"/admin/pages/{page.pk}/move/{target.pk}/confirm/", {}),
            (f"/admin/pages/{page.pk}/delete/", {}),
            (f"/admin/pages/{page.pk}/unpublish/", {}),
        ):
            response = client.post(url, data)
            # 200 is the copy form shown again with an error: the role cannot add under a parent
            assert response.status_code in (200, 302, 403, 404), url
    assert client.get(f"/admin/pages/{refused.pk}/copy/").status_code in REFUSED
    assert Page.objects.count() == total
    assert Page.objects.get(pk=allowed.pk).get_parent().pk == allowed.get_parent().pk
    assert Page.objects.get(pk=allowed.pk).live


def test_the_page_chooser_and_explorer_are_read_only_and_the_wagtail_pages_api_is_absent() -> None:
    client = _client(_with_role(roles.SITE_EDITOR))
    # Listing page titles in the chooser is read-only and accepted: the hook guards every edit.
    assert client.get("/admin/choose-page/").status_code == 200
    assert client.get("/api/v2/pages/").status_code == 404  # the Wagtail pages API is not installed


def test_images_documents_and_every_snippet_are_refused() -> None:
    from wagtail.snippets.models import get_snippet_models

    client = _client(_with_role(roles.SITE_EDITOR))
    paths = ["/admin/images/", "/admin/images/add/", "/admin/documents/", "/admin/documents/add/"]
    for model in get_snippet_models():
        meta = model._meta
        base = f"/admin/snippets/{meta.app_label}/{meta.model_name}/"
        paths += [base, f"{base}add/"]
    for path in paths:
        assert client.get(path).status_code in REFUSED, path


def test_every_manager_platform_route_is_refused() -> None:
    from apps.manager.urls import platform

    client = _client(_with_role(roles.SITE_EDITOR))
    paths = [
        f"/manager/platform/{pattern.pattern}"
        for pattern in platform[0]
        if hasattr(pattern, "name") and not pattern.pattern.converters and pattern.pattern.regex
    ]
    paths = [path for path in paths if path != "/manager/platform/"]  # the landing: no links
    assert paths
    for path in paths:
        if path.endswith("//"):
            path = path[:-1]
        assert client.get(path).status_code in (302, 403, 404), path


def test_unseed_removes_the_grant_and_the_seed_defers_or_raises_only_on_a_broken_tree() -> None:
    migration = importlib.import_module("apps.manager.migrations.0009_site_editor_role")
    migration.unseed(apps, None)
    assert not GroupPagePermission.objects.filter(group__name="Platform: site editor").exists()
    migration.seed(apps, None)
    assert GroupPagePermission.objects.filter(group__name="Platform: site editor").count() == 1
    # A fresh database has no permission row until post_migrate: the seed makes it, no error.
    Permission.objects.filter(
        codename="change_page", content_type__app_label="wagtailcore"
    ).delete()
    migration.seed(apps, None)
    assert GroupPagePermission.objects.filter(group__name="Platform: site editor").count() == 1
    # Pages without a root cannot be explained by migration order: that one raises.
    Page.objects.filter(depth=1).update(depth=2)
    with pytest.raises(RuntimeError):
        migration.seed(apps, None)

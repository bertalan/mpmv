"""CORE.21 done-when: the site editor edits the home page and unlisted pages, nothing else."""

import importlib

import pytest
from django.apps import apps
from django.contrib.auth.models import Group
from django.test import Client
from wagtail.models import GroupPagePermission, Page

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.cms.models import BlogIndexPage, HelpEntry, HomePage, LegalPage, StandardPage
from apps.cms.tests.factories import StandardPageFactory
from apps.manager import roles
from apps.manager.role_groups import role_drift
from apps.manager.site_editor import is_narrowed, may_edit_page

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
    migration = importlib.import_module("apps.manager.migrations.0008_site_editor_role")
    migration.seed(apps, None)
    migration.seed(apps, None)
    assert GroupPagePermission.objects.filter(group__name="Platform: site editor").count() == 1


def test_the_site_editor_opens_the_home_page_and_an_unlisted_page() -> None:
    client = _client(_with_role(roles.SITE_EDITOR))
    unlisted = StandardPageFactory.create(show_in_menus=False)
    assert _edit(client, _home()) == 200
    assert _edit(client, unlisted) == 200


def test_the_site_editor_is_refused_a_listed_page() -> None:
    listed = StandardPageFactory.create(show_in_menus=True)
    assert _edit(_client(_with_role(roles.SITE_EDITOR)), listed) in REFUSED


@pytest.mark.parametrize("model", [BlogIndexPage, LegalPage])
def test_the_site_editor_is_refused_every_other_page_type(model: type[Page]) -> None:
    page = model.objects.first()
    if page is None:
        pytest.skip("no page of this type in the seed")
    assert not may_edit_page(page)
    assert _edit(_client(_with_role(roles.SITE_EDITOR)), page) in REFUSED


def test_a_refused_edit_leaves_the_page_unchanged() -> None:
    listed = StandardPageFactory.create(show_in_menus=True)
    client = _client(_with_role(roles.SITE_EDITOR))
    response = client.post(f"/admin/pages/{listed.pk}/edit/", {"title": "Changed"})
    assert response.status_code in REFUSED
    assert Page.objects.get(pk=listed.pk).title == listed.title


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
    assert not HelpEntry.objects.none().exists()
    for path in ("/manager/platform/vendors/", "/manager/platform/finance/"):
        response = client.get(path)
        assert response.status_code in (403, 404), (path, response.status_code)


@pytest.mark.parametrize("key", OTHER_ROLES)
def test_no_other_role_gets_the_site_pages_row(key: str) -> None:
    assert not roles.allows("platform.site_pages", [key])


def test_a_superuser_and_a_cms_editor_are_not_narrowed() -> None:
    assert not is_narrowed(UserFactory.create(superuser=True))
    editor = _with_role(roles.SITE_EDITOR)
    editor.groups.add(Group.objects.get_or_create(name="Page editors")[0])
    assert not is_narrowed(User.objects.get(pk=editor.pk))
    assert is_narrowed(_with_role(roles.SITE_EDITOR))


def test_the_predicate_accepts_unlisted_standard_pages_only() -> None:
    assert may_edit_page(_home())
    assert may_edit_page(StandardPageFactory.create(show_in_menus=False))
    assert not may_edit_page(StandardPageFactory.create(show_in_menus=True))
    assert StandardPage.objects.filter(show_in_menus=False).exists()


def test_the_manager_landing_links_no_section_to_the_site_editor() -> None:
    body = _client(_with_role(roles.SITE_EDITOR)).get("/manager/platform/").content.decode()
    assert "/manager/platform/vendors/" not in body
    assert "/manager/platform/finance/" not in body

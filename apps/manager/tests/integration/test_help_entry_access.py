"""ARC.32 / CORE.18: help entries are edited by platform staff, by the role-permission matrix.

The `HelpEntry` snippet is content owned by the "Platform: moderation (... content)" row: the
Catalogue and moderation role edits, the platform owner reads, no other role has access and the
technical superuser (break-glass) holds none without a role. The check asks `roles.py` through
role membership, never `has_perm`.
"""

from typing import Any

import pytest
from django.contrib.auth.models import Group
from django.test import Client

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.cms.models import HelpEntry
from apps.core.i18n import primary_language
from apps.manager import roles
from apps.manager.wagtail_hooks import HELP_SECTION, HelpEntryPermissionPolicy

pytestmark = pytest.mark.django_db

POLICY = HelpEntryPermissionPolicy(HelpEntry)
EDIT_ACTIONS = ("add", "change", "delete")


def _with_role(key: str, **kwargs: object) -> User:
    user = UserFactory.create(staff=True, **kwargs)
    user.groups.add(Group.objects.get(name=roles.role(key).group))
    return User.objects.get(pk=user.pk)


def test_the_section_is_a_row_of_the_matrix() -> None:
    assert HELP_SECTION in roles.MATRIX


@pytest.mark.parametrize("key", roles.ROLE_KEYS)
def test_every_role_gets_what_the_matrix_row_gives(key: str) -> None:
    user = _with_role(key)
    edits = roles.allows(HELP_SECTION, [key], write=True)
    reads = roles.allows(HELP_SECTION, [key])
    for action in EDIT_ACTIONS:
        assert POLICY.user_has_permission(user, action) is edits, (key, action)
    assert POLICY.user_has_permission(user, "view") is reads
    assert POLICY.user_has_any_permission(user, EDIT_ACTIONS) is edits


def test_the_catalog_role_edits_and_the_owner_role_only_reads() -> None:
    assert roles.allows(HELP_SECTION, ["catalog"], write=True)
    assert roles.allows(HELP_SECTION, ["owner"])
    assert not roles.allows(HELP_SECTION, ["owner"], write=True)


def test_a_superuser_without_a_role_has_no_access() -> None:
    superuser = UserFactory.create(superuser=True)
    assert not POLICY.user_has_permission(superuser, "change")
    assert not POLICY.user_has_permission(superuser, "view")


def test_a_customer_or_an_anonymous_user_has_no_access() -> None:
    from django.contrib.auth.models import AnonymousUser

    assert not POLICY.user_has_permission(UserFactory.create(), "change")
    assert not POLICY.user_has_permission(AnonymousUser(), "view")


def test_a_model_permission_alone_does_not_open_the_snippet() -> None:
    user = UserFactory.create(staff=True, permissions=["cms.change_helpentry", "cms.add_helpentry"])
    assert not POLICY.user_has_permission(user, "change")


def test_the_instance_checks_follow_the_same_rule() -> None:
    entry = HelpEntry.objects.get(kind="general", locale__language_code=primary_language())
    catalog, support = _with_role("catalog"), _with_role("support")
    assert POLICY.user_has_permission_for_instance(catalog, "change", entry)
    assert not POLICY.user_has_permission_for_instance(support, "change", entry)
    editors = POLICY.users_with_permission("change")
    assert catalog in editors
    assert support not in editors


ADMIN_ACCESS = "wagtailadmin.access_admin"
ACCESS_ROLES = ("catalog", "owner")  # lane-a, #86: the roles that edit or read the help texts


def test_the_roles_of_the_help_section_hold_the_editors_admin_access() -> None:
    for key in roles.ROLE_KEYS:
        # CORE.21: the site editor holds the access too, for pages; it has no help-text right
        assert (ADMIN_ACCESS in roles.role(key).permissions) is (
            key in (*ACCESS_ROLES, "site_editor")
        ), key


def test_the_data_migration_adds_the_access_to_an_existing_database() -> None:
    """A database seeded before this change: the migration's sync adds it, touches nothing else."""
    import importlib

    from django.apps import apps
    from django.contrib.auth.models import Permission

    from apps.manager.role_groups import role_drift

    access = Permission.objects.get(content_type__app_label="wagtailadmin", codename="access_admin")
    group = Group.objects.get(name=roles.role("catalog").group)
    group.permissions.remove(access)
    assert role_drift()  # the drift check sees the missing permission
    migration = importlib.import_module("apps.manager.migrations.0003_role_groups_admin_access")
    migration.sync(apps, None)
    assert role_drift() == []
    assert access in group.permissions.all()


@pytest.mark.parametrize("key", ACCESS_ROLES)
def test_a_role_with_the_help_section_reaches_the_editors_admin_help(key: str) -> None:
    """Through the role group alone: no permission is added to the user."""
    client = Client()
    verified_login(client, _with_role(key))
    response = client.get("/admin/")
    assert response.status_code == 200
    assert "data-admin-help-open" in response.content.decode()
    assert client.get("/admin/snippets/cms/helpentry/").status_code == 200


NO_ADMIN_ROLES = [k for k in roles.ROLE_KEYS if k not in (*ACCESS_ROLES, "site_editor")]


@pytest.mark.parametrize("key", NO_ADMIN_ROLES)
def test_the_other_roles_do_not_reach_the_editors_admin(key: str) -> None:
    client = Client()
    verified_login(client, _with_role(key))
    for path in ("/admin/", "/admin/snippets/cms/helpentry/"):
        response = client.get(path)
        assert response.status_code != 200, (key, path)
        assert "data-admin-help-open" not in response.content.decode()


def test_the_snippet_list_is_refused_to_a_role_the_matrix_denies_even_with_admin_access() -> None:
    user = _with_role("support", permissions=[ADMIN_ACCESS])
    client = Client()
    verified_login(client, user)
    assert client.get("/admin/snippets/cms/helpentry/").status_code != 200


# --- ARC.36: a row that comes from a repository file is read-only for everyone

BASE = "/admin/snippets/cms/helpentry/"


def _file_row() -> HelpEntry:
    from apps.cms import help_sync

    help_sync.sync_help()
    return HelpEntry.objects.get(
        kind="general", locale__language_code=primary_language(), source="file"
    )


def _staff_row() -> HelpEntry:
    from wagtail.models import Locale

    return HelpEntry.objects.create(
        locale=Locale.objects.get(language_code=primary_language()),
        kind="route",
        key="x:y",
        title="Mine",
    )


def _login(who: str) -> Client:
    """`catalog`: the role. `superuser`: a superuser who also holds the catalog role group."""
    if who == "catalog":
        user = _with_role("catalog")
    else:
        user = UserFactory.create(superuser=True, staff=True)
        user.groups.add(Group.objects.get(name=roles.role("catalog").group))
        user = User.objects.get(pk=user.pk)
    client = Client()
    verified_login(client, user)
    return client


def _refused(response: Any) -> bool:
    """Wagtail answers a PermissionDenied in the admin with a redirect home (or a plain 403)."""
    return bool(
        response.status_code == 403
        or (response.status_code == 302 and response["Location"] == "/admin/")
    )


def test_the_policy_refuses_writes_on_a_file_row_and_allows_a_staff_row() -> None:
    user = _with_role("catalog")
    file_row, staff_row = _file_row(), _staff_row()
    for action in ("change", "delete", "add"):
        assert not POLICY.user_has_permission_for_instance(user, action, file_row), action
    assert POLICY.user_has_permission_for_instance(user, "view", file_row)
    for action in ("change", "delete"):
        assert POLICY.user_has_permission_for_instance(user, action, staff_row), action


@pytest.mark.parametrize("who", ["catalog", "superuser"])
def test_edit_and_delete_on_a_file_row_are_refused_and_change_nothing(who: str) -> None:
    row = _file_row()
    before = (row.title, row.body)
    client = _login(who)
    assert _refused(client.get(f"{BASE}edit/{row.pk}/"))
    edit = client.post(f"{BASE}edit/{row.pk}/", {"title": "HACK", "body": "x", "key": ""})
    assert _refused(edit)
    assert _refused(client.get(f"{BASE}delete/{row.pk}/"))
    assert _refused(client.post(f"{BASE}delete/{row.pk}/"))
    assert _refused(client.get(f"{BASE}copy/{row.pk}/"))
    client.post(f"/admin/snippets/bulk/cms/helpentry/delete/?id={row.pk}", {"id": row.pk})
    row.refresh_from_db()  # still exists
    assert (row.title, row.body, row.source) == (*before, "file")


def test_a_staff_row_stays_editable_and_deletable() -> None:
    row = _staff_row()
    client = _login("catalog")
    assert client.get(f"{BASE}edit/{row.pk}/").status_code == 200
    assert client.get(f"{BASE}delete/{row.pk}/").status_code == 200
    client.post(f"{BASE}delete/{row.pk}/")
    assert not HelpEntry.objects.filter(pk=row.pk).exists()


def test_the_add_view_refuses_a_session_below_the_gate_level() -> None:
    from apps.manager.wagtail_hooks import HelpEntryCreateView

    assert getattr(HelpEntryCreateView.post, "session_action", None) is not None
    assert getattr(HelpEntryCreateView.put, "session_action", None) is not None

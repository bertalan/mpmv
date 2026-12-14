"""CORE.18 2/2: the role assignment service and the "Staff and roles" page (spec 02).

Done-when items covered here: incompatible pairs, last owner, step-up and AuditLog on grant and
revocation, platform roles and vendor membership mutually exclusive, only the platform owner
assigns (404 for everyone else), the owner's self-assignment with a reason and an email, the
one-person-team setting and its permanent warning.
"""

import json
import re

import pytest
from django.apps import apps as django_apps
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.test import Client
from django.utils.html import escape

from apps.accounts import levels
from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.core.audit import AuditContext
from apps.core.models import AuditLog, OutboxEmail
from apps.manager import roles, staff_roles
from apps.manager.role_groups import sync_role_groups, user_roles
from apps.vendors.tests.factories import VendorMemberFactory
from tests.i18n import translated

NOT_STAFF = (
    "Only an account created as staff can receive a platform role; "
    "create the staff account in the Django admin first."
)
IS_CUSTOMER = "That account is a customer (it has placed orders), so it cannot receive a role."
SELF_NEEDS_REASON = "Giving yourself a role needs a reason."
LAST_OWNER = "The last platform owner cannot be removed or demoted."
TOGETHER = (
    "%(names)s cannot be held by one person unless a superuser switches on the "
    "one-person-team setting."
)

pytestmark = pytest.mark.django_db
CTX = AuditContext(actor_label="staff:test", source=AuditLog.Source.ADMIN)
URL = "/manager/platform/staff/"


def staff(key: str | None = None, **kwargs: object) -> User:
    return UserFactory.create(platform_role=key, **kwargs)


def held(user: User) -> frozenset[str]:
    return user_roles(User.objects.get(pk=user.pk))


def test_a_grant_adds_the_group_and_is_audited_with_before_and_after() -> None:
    owner, target = staff("owner"), UserFactory.create(staff=True)
    changes = staff_roles.grant_role(target, "support", actor=owner, ctx=CTX)
    target.refresh_from_db()
    assert held(target) == {"support"}
    assert not changes.is_empty
    entry = AuditLog.objects.get(action=staff_roles.GRANT_ACTION)
    assert entry.before is not None
    assert entry.after is not None
    assert entry.before["roles"] == []
    assert entry.after["roles"] == ["support"]


def test_a_dry_run_changes_nothing_and_returns_the_change() -> None:
    owner, target = staff("owner"), UserFactory.create(staff=True)
    changes = staff_roles.grant_role(target, "support", actor=owner, ctx=CTX, dry_run=True)
    assert not changes.is_empty
    target.refresh_from_db()
    assert held(target) == frozenset()
    assert not AuditLog.objects.filter(action=staff_roles.GRANT_ACTION).exists()


def test_granting_a_role_already_held_is_a_no_op() -> None:
    owner, target = staff("owner"), staff("support")
    assert staff_roles.grant_role(target, "support", actor=owner, ctx=CTX).is_empty


@pytest.mark.parametrize("actor_key", [None, "config", "catalog", "finance", "support"])
def test_only_the_platform_owner_assigns(actor_key: str | None) -> None:
    actor, target = staff(actor_key), UserFactory.create(staff=True)
    with pytest.raises(PermissionDenied):
        staff_roles.grant_role(target, "support", actor=actor, ctx=CTX)
    assert held(target) == frozenset()


def test_a_superuser_without_a_role_does_not_assign() -> None:
    target = UserFactory.create(staff=True)
    with pytest.raises(PermissionDenied):
        staff_roles.grant_role(target, "support", actor=UserFactory.create(superuser=True), ctx=CTX)


def test_a_vendor_member_is_refused() -> None:
    member = VendorMemberFactory.create().user
    with pytest.raises(staff_roles.RoleAssignmentError):
        staff_roles.grant_role(member, "support", actor=staff("owner"), ctx=CTX)
    assert held(member) == frozenset()


def test_a_customer_account_is_refused_a_role() -> None:
    customer = UserFactory.create()  # not created as staff
    with pytest.raises(staff_roles.RoleAssignmentError, match=re.escape(translated(NOT_STAFF))):
        staff_roles.grant_role(customer, "support", actor=staff("owner"), ctx=CTX)
    customer.refresh_from_db()
    assert held(customer) == frozenset()
    assert not customer.is_staff


def test_a_superuser_account_without_is_staff_is_eligible() -> None:
    target = UserFactory.create(superuser=True)
    target.is_staff = False
    target.save(update_fields=["is_staff"])
    staff_roles.grant_role(target, "support", actor=staff("owner"), ctx=CTX)
    assert held(target) == {"support"}


def test_an_account_with_orders_is_refused_even_when_marked_staff() -> None:
    from apps.orders.tests.factories import OrderFactory

    buyer = UserFactory.create(staff=True)
    OrderFactory.create(customer=buyer)
    with pytest.raises(staff_roles.RoleAssignmentError, match=re.escape(translated(IS_CUSTOMER))):
        staff_roles.grant_role(buyer, "support", actor=staff("owner"), ctx=CTX)


def test_an_inactive_account_is_refused() -> None:
    with pytest.raises(staff_roles.RoleAssignmentError):
        staff_roles.grant_role(
            UserFactory.create(is_active=False), "support", actor=staff("owner"), ctx=CTX
        )


def test_finance_and_config_together_are_refused_unless_one_person_team(settings: object) -> None:
    owner, target = staff("owner"), staff("finance")
    with pytest.raises(staff_roles.RoleAssignmentError) as refused:
        staff_roles.grant_role(target, "config", actor=owner, ctx=CTX)
    labels = [str(roles.role(k).label) for k in ("finance", "config")]
    assert str(refused.value) in {
        translated(TOGETHER) % {"names": " + ".join(pair)} for pair in (labels, labels[::-1])
    }
    assert held(target) == {"finance"}
    settings.FEATURE_FLAGS = {"one_person_team": True}  # type: ignore[attr-defined]
    staff_roles.grant_role(target, "config", actor=owner, ctx=CTX)
    assert held(target) == {"finance", "config"}


def test_the_owner_cannot_give_themselves_the_incompatible_second_role() -> None:
    owner = staff("owner")
    staff_roles.grant_role(owner, "finance", actor=owner, ctx=CTX, reason="cover")
    with pytest.raises(staff_roles.RoleAssignmentError):
        staff_roles.grant_role(owner, "config", actor=owner, ctx=CTX, reason="cover")


def test_self_assignment_needs_a_reason_and_emails_the_other_owners_and_superusers() -> None:
    owner, other_owner = staff("owner"), staff("owner")
    superuser = UserFactory.create(superuser=True)
    staff("support")  # not a recipient
    with pytest.raises(
        staff_roles.RoleAssignmentError, match=re.escape(translated(SELF_NEEDS_REASON))
    ):
        staff_roles.grant_role(owner, "support", actor=owner, ctx=CTX)
    assert held(owner) == {"owner"}
    staff_roles.grant_role(owner, "support", actor=owner, ctx=CTX, reason="cover leave")
    assert held(owner) == {"owner", "support"}
    entry = AuditLog.objects.get(action=staff_roles.GRANT_ACTION)
    assert entry.before is not None
    assert entry.after is not None
    assert entry.after["reason"] == "cover leave"
    recipients = set(OutboxEmail.objects.values_list("recipient", flat=True))
    assert recipients == {other_owner.email, superuser.email}


def test_a_revocation_is_audited_and_keeps_the_staff_account() -> None:
    owner, target = staff("owner"), staff("support")
    staff_roles.revoke_role(target, "support", actor=owner, ctx=CTX)
    target.refresh_from_db()
    assert held(target) == frozenset()
    assert target.is_staff  # the account stays a staff account, only without a role
    entry = AuditLog.objects.get(action=staff_roles.REVOKE_ACTION)
    assert entry.before is not None
    assert entry.after is not None
    assert entry.before["roles"] == ["support"]
    assert entry.after["roles"] == []


def test_a_revocation_keeps_is_staff_while_another_role_remains() -> None:
    owner, target = staff("owner"), staff("support")
    staff_roles.grant_role(target, "catalog", actor=owner, ctx=CTX)
    staff_roles.revoke_role(target, "support", actor=owner, ctx=CTX)
    target.refresh_from_db()
    assert held(target) == {"catalog"}
    assert target.is_staff


def test_the_last_platform_owner_is_never_removed() -> None:
    owner = staff("owner")
    with pytest.raises(staff_roles.RoleAssignmentError, match=re.escape(translated(LAST_OWNER))):
        staff_roles.revoke_role(owner, "owner", actor=owner, ctx=CTX)
    assert held(owner) == {"owner"}
    second = staff("owner")
    staff_roles.revoke_role(second, "owner", actor=owner, ctx=CTX)
    assert held(second) == frozenset()


def test_a_revocation_dry_run_changes_nothing() -> None:
    owner, target = staff("owner"), staff("support")
    changes = staff_roles.revoke_role(target, "support", actor=owner, ctx=CTX, dry_run=True)
    assert not changes.is_empty
    assert held(target) == {"support"}


@pytest.mark.django_db(transaction=True)
def test_two_owners_revoking_each_other_at_once_leave_exactly_one_owner() -> None:
    import threading

    from django.db import connection

    # transaction=True flushes the tables, the seeded role groups with them.
    sync_role_groups(Group, Permission, ContentType, django_apps.get_model)
    first, second = staff("owner"), staff("owner")
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def revoke(actor_pk: int, target_pk: int) -> None:
        try:
            actor, target = User.objects.get(pk=actor_pk), User.objects.get(pk=target_pk)
            barrier.wait(timeout=10)
            try:
                staff_roles.revoke_role(target, "owner", actor=actor, ctx=CTX)
                outcomes.append("ok")
            except staff_roles.RoleAssignmentError:
                outcomes.append("refused")
        finally:
            connection.close()

    threads = [
        threading.Thread(target=revoke, args=(first.pk, second.pk)),
        threading.Thread(target=revoke, args=(second.pk, first.pk)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads)
    assert sorted(outcomes) == ["ok", "refused"]
    assert staff_roles.platform_owners().count() == 1


def test_revoking_owner_also_removes_a_directly_granted_owner_permission() -> None:
    owner = staff("owner")
    mixed = staff("owner", permissions=["core.platform_owner"])  # group and direct permission
    staff_roles.revoke_role(mixed, "owner", actor=owner, ctx=CTX)
    mixed.refresh_from_db()
    assert held(mixed) == frozenset()
    assert not staff_roles.platform_owners().filter(pk=mixed.pk).exists()
    entry = AuditLog.objects.get(action=staff_roles.REVOKE_ACTION)
    assert entry.before is not None
    assert entry.after is not None
    assert entry.before["roles"] == ["owner"]
    assert entry.after["roles"] == []


def test_a_direct_only_owner_can_be_revoked_and_the_last_owner_rule_still_holds() -> None:
    bootstrap = UserFactory.create(staff=True, permissions=["core.platform_owner"])
    with pytest.raises(staff_roles.RoleAssignmentError, match=re.escape(translated(LAST_OWNER))):
        staff_roles.revoke_role(bootstrap, "owner", actor=bootstrap, ctx=CTX)
    other = staff("owner")
    staff_roles.revoke_role(bootstrap, "owner", actor=other, ctx=CTX)
    assert not staff_roles.platform_owners().filter(pk=bootstrap.pk).exists()


# --- The page


def login(client: Client, user: User, **kwargs: object) -> None:
    verified_login(client, user, **kwargs)  # type: ignore[arg-type]


def grant_post(email: str, role: str, reason: str = "") -> dict[str, str]:
    return {"action": "grant", "email": email, "role": role, "reason": reason}


def test_the_owner_sees_the_staff_list(client: Client) -> None:
    owner, support = staff("owner"), staff("support", full_name="Sam Support")
    login(client, owner)
    page = client.get(URL)
    assert page.status_code == 200
    assert support.email in page.text
    assert 'href="/manager/platform/staff/"' in page.text


@pytest.mark.parametrize("key", [None, "config", "catalog", "finance", "support"])
def test_everyone_but_the_owner_gets_404_on_get_and_post_and_nothing_changes(
    client: Client, key: str | None
) -> None:
    actor, target = staff(key), UserFactory.create(staff=True)
    login(client, actor)
    refused = (403, 404)  # 403: the gate's explanatory page for a user with no platform role
    assert client.get(URL).status_code in refused
    assert client.post(URL, grant_post(target.email, "support")).status_code in refused
    assert held(target) == frozenset()


def test_a_vendor_member_and_a_superuser_without_a_role_get_404(client: Client) -> None:
    for user in (VendorMemberFactory.create().user, UserFactory.create(superuser=True)):
        login(client, user)
        assert client.get(URL).status_code in (403, 404)
        assert client.post(URL, grant_post("x@example.com", "support")).status_code in (403, 404)


def test_a_grant_through_the_page(client: Client) -> None:
    owner, target = staff("owner"), UserFactory.create(staff=True)
    login(client, owner)
    response = client.post(URL, grant_post(target.email, "support"))
    assert response.status_code == 302
    assert held(target) == {"support"}


def test_a_grant_without_operational_mode_is_refused_with_an_explanation(client: Client) -> None:
    owner, target = staff("owner"), UserFactory.create(staff=True)
    login(client, owner, level=levels.NO_WINDOW)
    response = client.post(URL, grant_post(target.email, "support"))
    assert response.status_code == 403
    assert held(target) == frozenset()
    assert AuditLog.objects.filter(action=staff_roles.GRANT_ACTION).count() == 0


def test_a_grant_without_a_recent_step_up_is_refused(client: Client) -> None:
    owner, target = staff("owner"), UserFactory.create(staff=True)
    login(client, owner, verified_at=1.0)
    response = client.post(URL, grant_post(target.email, "support"))
    assert response.status_code in (302, 403)
    assert held(target) == frozenset()


def test_the_owner_role_needs_a_fresh_passkey(client: Client) -> None:
    owner, target = staff("owner"), UserFactory.create(staff=True)
    login(client, owner)  # operational, but no passkey
    response = client.post(URL, grant_post(target.email, "owner"))
    assert response.status_code == 302
    assert "/mfa/" in response["Location"]
    assert held(target) == frozenset()
    login(client, owner, passkey=True)
    assert client.post(URL, grant_post(target.email, "owner")).status_code == 302
    assert held(target) == {"owner"}


def test_a_revocation_through_the_page_needs_the_same_step_up(client: Client) -> None:
    owner, target = staff("owner"), staff("support")
    login(client, owner, level=levels.NO_WINDOW)
    post = {"action": "revoke", "email": target.email, "role": "support", "reason": ""}
    assert client.post(URL, post).status_code == 403
    assert held(target) == {"support"}
    login(client, owner)
    assert client.post(URL, post).status_code == 302
    assert held(target) == frozenset()


def test_a_refusal_is_shown_on_the_page_and_changes_nothing(client: Client) -> None:
    owner, target = staff("owner"), staff("finance")
    login(client, owner)
    response = client.post(URL, grant_post(target.email, "config"))
    assert response.status_code == 200
    after_names = translated(TOGETHER).split("%(names)s", 1)[1]
    assert escape(after_names) in response.text
    assert held(target) == {"finance"}


def test_an_unknown_email_or_role_changes_nothing(client: Client) -> None:
    owner = staff("owner")
    login(client, owner)
    assert client.post(URL, grant_post("nobody@example.com", "support")).status_code == 200
    assert client.post(URL, grant_post(owner.email, "wizard")).status_code == 200
    assert AuditLog.objects.filter(action=staff_roles.GRANT_ACTION).count() == 0


WARNING = translated(
    "The one-person-team setting is on: one person may hold incompatible roles, such as "
    "Finance and payments with Configuration and tax. Every such grant is audited."
)


def test_the_one_person_team_warning_is_permanent_while_the_setting_is_on(
    client: Client, settings: object
) -> None:
    login(client, staff("owner"))
    assert WARNING not in client.get(URL).text
    settings.FEATURE_FLAGS = {"one_person_team": True}  # type: ignore[attr-defined]
    assert WARNING in client.get(URL).text


def test_the_audit_entry_of_a_grant_carries_no_email_address(client: Client) -> None:
    owner, target = staff("owner"), UserFactory.create(staff=True)
    login(client, owner)
    client.post(URL, grant_post(target.email, "support"))
    entry = AuditLog.objects.get(action=staff_roles.GRANT_ACTION)
    assert entry.before is not None
    assert entry.after is not None
    assert target.email not in json.dumps([entry.before, entry.after, entry.actor_label])
    assert Group.objects.get(name=roles.role("support").group).user_set.filter(pk=target.pk)

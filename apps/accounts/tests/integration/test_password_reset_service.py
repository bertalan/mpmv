"""CORE.33 (1/2): the customer password reset service.

The reset link is a CORE.15 secure action link without a session: it works once and expires
(server side), an unknown or staff email gets the same answer as a known one, every session of
the user ends, and every step is audited.
"""

import datetime as dt
import re
import secrets
import time
from dataclasses import replace
from unittest import mock

import pytest
from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext

from apps.accounts import password_reset as reset
from apps.accounts import services
from apps.accounts.engine import action_nonce_digest
from apps.accounts.models import ActionLinkUse, User, UserSession
from apps.accounts.services import (
    ACCOUNT_KEY_PREFIX,
    ACCOUNT_LOCKOUT,
    IP_LOCKOUT,
    UNKNOWN_ACCOUNT,
    ActionLinkSpent,
    check_action_token,
    issue_action_token,
    login_retry_after,
    record_failed_login,
    spend_session_free_link,
)
from apps.accounts.tests.factories import UserFactory
from apps.core.audit import AuditContext
from apps.core.models import AuditLog, OutboxEmail, Throttle
from apps.core.tasks import list_jobs

pytestmark = pytest.mark.django_db

JOB = "accounts.send_password_reset"
IP = "203.0.113.9"
CTX = AuditContext(actor_label="anonymous", source=AuditLog.Source.SYSTEM, ip=IP)


@pytest.fixture
def password() -> str:
    return secrets.token_urlsafe(16)


@pytest.fixture
def customer(password: str) -> User:
    return UserFactory.create(email="rider@example.com", password=password)


@pytest.fixture(autouse=True)
def _no_breach_lookup() -> object:
    with mock.patch("apps.accounts.breach.password_is_breached", return_value=False):
        yield


def request_link(email: str, ip: str = IP) -> None:
    """A reset request, then the queued job it left (the worker is not running in a test)."""
    before = {job.id for job in list_jobs(JOB)}
    reset.request_password_reset(email, ip=ip)
    for job in list_jobs(JOB):
        if job.id not in before:
            reset.deliver_reset_request(**job.task_kwargs)


def issued_link(user: User) -> str:
    """The token of a fresh reset link, as the mail carries it."""
    before = {m.pk for m in sent_mails()}
    request_link(user.email)
    mail = sent_mails()[-1]
    assert mail.pk not in before  # the newest mail, never an older (revoked) link
    url = mail.context_data["action_url"]
    match = re.fullmatch(r"https?://[^/]+/account/password/reset/([^/]+)/", url)
    assert match
    return match.group(1)


def sent_mails() -> list[OutboxEmail]:
    # OutboxEmail has no default ordering: without order_by, "[-1]" could pick an older mail
    return list(OutboxEmail.objects.filter(template_key=reset.RESET_EMAIL_TEMPLATE).order_by("pk"))


def new_password() -> str:
    return secrets.token_urlsafe(18)


def test_known_email_queues_one_mail_with_a_usable_link(customer: User) -> None:
    request_link("Rider@Example.com ")
    (mail,) = sent_mails()
    assert mail.recipient == customer.email
    token = re.search(r"/reset/([^/]+)/", mail.context_data["action_url"]).group(1)  # type: ignore[union-attr]
    assert reset.resolve_reset_link(token) == customer


def test_unknown_email_queues_nothing_and_looks_the_same(customer: User) -> None:
    # The call returns nothing and raises nothing for either address: no flag tells them apart.
    request_link(customer.email)
    request_link("nobody@example.com")
    assert len(sent_mails()) == 1


def test_known_and_unknown_requests_write_the_same_audit_shape(customer: User) -> None:
    request_link(customer.email)
    request_link("nobody@example.com")
    rows = AuditLog.objects.filter(action=reset.RESET_REQUESTED)
    assert rows.count() == 2  # same work on both paths: one audit row each
    unknown = rows.get(target_key=UNKNOWN_ACCOUNT)
    assert "nobody" not in str(unknown.__dict__)  # the typed address is never stored


def test_inactive_and_privileged_accounts_get_no_mail() -> None:
    UserFactory.create(email="off@example.com", is_active=False)
    UserFactory.create(email="boss@example.com", staff=True)
    request_link("off@example.com")
    request_link("boss@example.com")
    assert sent_mails() == []


def _privileged(kind: str) -> User:
    user = UserFactory.create(email=f"{kind}@example.com")
    if kind == "staff":
        user.is_staff = True
    elif kind == "superuser":
        user.is_superuser = True
    elif kind == "group":
        user.groups.add(Group.objects.create(name="support"))
    else:
        permission = Permission.objects.first()
        assert permission is not None
        user.user_permissions.add(permission)
    user.save()
    return user


@pytest.mark.parametrize("kind", ["staff", "superuser", "group", "permission"])
def test_staff_address_gets_the_unknown_answer(kind: str, customer: User) -> None:
    staff = _privileged(kind)
    with CaptureQueriesContext(connection) as unknown:
        reset.request_password_reset("nobody@example.com", ip=IP)
    with CaptureQueriesContext(connection) as privileged:
        reset.request_password_reset(staff.email, ip=IP)
    assert len(privileged) == len(unknown)  # the request path does the same work
    jobs = list_jobs(JOB)
    assert len(jobs) == 2
    assert all(set(job.task_kwargs) == {"sealed_address", "ip"} for job in jobs)
    assert staff.email not in str([job.task_kwargs for job in jobs])  # sealed, never plain
    for job in jobs:
        reset.deliver_reset_request(**job.task_kwargs)
    assert sent_mails() == []
    assert not AuditLog.objects.filter(action="accounts.action_link.sent").exists()
    rows = AuditLog.objects.filter(action=reset.RESET_REQUESTED)
    assert rows.get(target_key=UNKNOWN_ACCOUNT)
    # staff see the attempt on the real account, flagged as no link sent
    assert rows.get(target_key=str(staff.public_id)).after == {"eligible": False}


def test_request_path_costs_the_same_for_every_address(customer: User) -> None:
    others = [_privileged("staff"), _privileged("group"), UserFactory.create(is_active=False)]
    addresses = ["nobody@example.com", customer.email, *(user.email for user in others)]
    counts = []
    for address in addresses:
        with CaptureQueriesContext(connection) as queries:
            reset.request_password_reset(address, ip=IP)
        counts.append(len(queries))
    assert len(set(counts)) == 1


def test_link_host_is_the_configured_site_not_a_request_host(customer: User) -> None:
    request_link(customer.email)
    url = sent_mails()[0].context_data["action_url"]
    assert url.startswith(settings.SITE_BASE_URL.rstrip("/") + "/")


def test_inactive_address_is_treated_as_unknown() -> None:
    UserFactory.create(email="off@example.com", is_active=False)
    request_link("off@example.com")
    assert sent_mails() == []
    assert AuditLog.objects.get(action=reset.RESET_REQUESTED).target_key == UNKNOWN_ACCOUNT


def test_a_customer_promoted_after_the_mail_loses_the_link(customer: User) -> None:
    token = issued_link(customer)
    customer.groups.add(Group.objects.create(name="support"))
    assert reset.resolve_reset_link(token) is None
    with pytest.raises(reset.InvalidResetLink):
        reset.complete_reset(token, new_password(), ctx=CTX)
    customer.is_staff = True
    customer.save()
    assert reset.resolve_reset_link(token) is None


def test_sign_in_ip_lockout_applies_to_both_steps() -> None:
    for _ in range(IP_LOCKOUT.free_attempts + 1):
        record_failed_login(None, IP)
    assert login_retry_after(None, IP)
    assert reset.request_retry_after(IP) > dt.timedelta(0)
    assert reset.confirm_retry_after(IP) > dt.timedelta(0)
    assert not reset.request_retry_after("198.51.100.77")


def test_account_lockout_does_not_block_the_request_step(customer: User) -> None:
    for _ in range(ACCOUNT_LOCKOUT.free_attempts + 1):
        record_failed_login(customer.email, "198.51.100.5")
    assert login_retry_after(customer.email, None)
    assert not reset.request_retry_after(IP)  # the reset is the way out of an account lock


@override_settings(CAPTCHA_ENABLED=False)
def test_captcha_requirement_follows_the_setting() -> None:
    assert reset.captcha_required() is False
    with override_settings(CAPTCHA_ENABLED=True):
        assert reset.captcha_required() is True


# four links for one address: above the default per-address hourly limit of three
@override_settings(PASSWORD_RESET_EMAIL_LIMIT=10)
def test_refused_links_are_audited_against_the_account(customer: User) -> None:
    expired = issued_link(customer)
    later = time.time() + reset.reset_lifetime_seconds() + 5
    with pytest.raises(reset.InvalidResetLink):
        reset.complete_reset(expired, new_password(), ctx=CTX, now=later)
    revoked = issued_link(customer)
    issued_link(customer)  # a newer link revokes the one above
    with pytest.raises(reset.InvalidResetLink):
        reset.complete_reset(revoked, new_password(), ctx=CTX)
    used = issued_link(customer)
    reset.complete_reset(used, new_password(), ctx=CTX)
    with pytest.raises(reset.InvalidResetLink):
        reset.complete_reset(used, new_password(), ctx=CTX)
    reasons = {
        (row.after or {})["reason"]
        for row in AuditLog.objects.filter(action="accounts.action_link.refused")
    }
    assert {"expired", "revoked"} <= reasons
    assert "revoked" in reasons  # a password change revokes the link before its use is looked at


def test_a_parallel_winner_makes_the_loser_fail_and_changes_nothing(
    customer: User, password: str
) -> None:
    token = issued_link(customer)
    nonce = check_action_token(token).claims.nonce  # type: ignore[union-attr]

    def winner_commits_first(user: User, new: str, *, ctx: AuditContext) -> None:
        ActionLinkUse.objects.create(
            nonce_digest=action_nonce_digest(nonce),
            purpose=reset.PURPOSE,
            object_key=str(user.public_id),
            user=user,
        )

    with (
        mock.patch.object(reset, "complete_password_reset", winner_commits_first),
        pytest.raises(reset.InvalidResetLink),
    ):
        reset.complete_reset(token, new_password(), ctx=CTX)
    customer.refresh_from_db()
    assert customer.check_password(password)


def test_per_email_limit_is_silent(customer: User) -> None:
    limit = 2
    with override_settings(PASSWORD_RESET_EMAIL_LIMIT=limit):
        for _ in range(limit + 3):
            request_link(customer.email)
    assert len(sent_mails()) == limit


def test_per_ip_limit_returns_a_wait() -> None:
    with override_settings(PASSWORD_RESET_IP_LIMIT=2):
        assert not reset.request_retry_after(IP)
        assert not reset.request_retry_after(IP)
        assert reset.request_retry_after(IP) > dt.timedelta(0)
        assert not reset.request_retry_after("198.51.100.4")


def test_token_expires(customer: User) -> None:
    token = issued_link(customer)
    later = time.time() + reset.reset_lifetime_seconds() + 5
    assert reset.resolve_reset_link(token, now=later) is None
    with pytest.raises(reset.InvalidResetLink):
        reset.complete_reset(token, new_password(), ctx=CTX, now=later)


def test_link_works_once(customer: User) -> None:
    token = issued_link(customer)
    fresh = new_password()
    reset.complete_reset(token, fresh, ctx=CTX)
    customer.refresh_from_db()
    assert customer.check_password(fresh)
    assert reset.resolve_reset_link(token) is None
    with pytest.raises(reset.InvalidResetLink):
        reset.complete_reset(token, new_password(), ctx=CTX)
    customer.refresh_from_db()
    assert customer.check_password(fresh)


def test_single_use_is_recorded_on_the_server(customer: User) -> None:
    token = issued_link(customer)
    reset.complete_reset(token, new_password(), ctx=CTX)
    use = ActionLinkUse.objects.get()
    assert (use.purpose, use.user) == (reset.PURPOSE, customer)
    assert token not in use.nonce_digest
    assert AuditLog.objects.filter(action="accounts.action_link.used").count() == 1


def test_a_newer_link_revokes_the_older_one(customer: User) -> None:
    older = issued_link(customer)
    newer = issued_link(customer)
    assert reset.resolve_reset_link(older) is None
    assert reset.resolve_reset_link(newer) == customer


def test_continue_post_never_signs_in_with_a_reset_link(customer: User) -> None:
    token = issued_link(customer)
    client = Client()
    response = client.post("/account/link/continue/", {"token": token})
    assert "_auth_user_id" not in client.session
    assert response.status_code == 302
    assert not ActionLinkUse.objects.exists()
    assert reset.resolve_reset_link(token) == customer  # still usable on its own page


def test_a_wrong_version_or_garbage_token_is_not_a_reset_link(customer: User) -> None:
    token = issue_action_token(
        purpose=reset.PURPOSE, object_key=str(customer.public_id), version="2", recipient=customer
    )
    assert reset.resolve_reset_link(token) is None  # wrong version
    assert reset.resolve_reset_link("x" * 5000) is None
    assert reset.resolve_reset_link("garbage") is None


def test_link_dies_after_another_password_change(customer: User) -> None:
    token = issued_link(customer)
    customer.set_password(new_password())
    customer.save()
    assert reset.resolve_reset_link(token) is None
    with pytest.raises(reset.InvalidResetLink):
        reset.complete_reset(token, new_password(), ctx=CTX)


def test_garbage_links_are_refused_the_same_way(customer: User) -> None:
    for token in ("", "!!", "MQ", "x" * 5000):
        assert reset.resolve_reset_link(token) is None
        with pytest.raises(reset.InvalidResetLink):
            reset.complete_reset(token, new_password(), ctx=CTX)


def test_a_link_changes_only_its_own_users_password(customer: User, password: str) -> None:
    other = UserFactory.create()
    token = issued_link(other)
    assert reset.resolve_reset_link(token) == other
    reset.complete_reset(token, new_password(), ctx=CTX)
    customer.refresh_from_db()
    assert customer.check_password(password)  # untouched: only `other`'s password changed


def test_inactive_user_cannot_complete(customer: User) -> None:
    token = issued_link(customer)
    customer.is_active = False
    customer.save()
    assert reset.resolve_reset_link(token) is None


def test_every_session_of_the_user_ends(customer: User, password: str) -> None:
    clients = [Client(), Client()]
    for client in clients:
        assert client.login(username=customer.email, password=password)
    bystander = UserFactory.create(password=password)
    other = Client()
    assert other.login(username=bystander.email, password=password)
    assert UserSession.objects.filter(user=customer).count() == 2
    token = issued_link(customer)
    reset.complete_reset(token, new_password(), ctx=CTX)
    assert not UserSession.objects.filter(user=customer).exists()
    for client in clients:
        assert "_auth_user_id" not in client.session
    assert UserSession.objects.filter(user=bystander).count() == 1


def test_completion_is_audited_without_secrets(customer: User) -> None:
    token = issued_link(customer)
    fresh = new_password()
    reset.complete_reset(token, fresh, ctx=CTX)
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert reset.RESET_COMPLETED in actions
    assert "accounts.sessions.ended" in actions
    dump = " ".join(str(row.__dict__) for row in AuditLog.objects.all())
    assert fresh not in dump
    assert token not in dump


def test_weak_password_changes_nothing_and_keeps_the_link(customer: User) -> None:
    token = issued_link(customer)
    before = customer.password
    with pytest.raises(ValidationError):
        reset.complete_reset(token, "short", ctx=CTX)
    customer.refresh_from_db()
    assert customer.password == before
    assert reset.resolve_reset_link(token) == customer


def test_breached_password_is_refused(customer: User) -> None:
    token = issued_link(customer)
    with (
        mock.patch("apps.accounts.breach.password_is_breached", return_value=True),
        pytest.raises(ValidationError),
    ):
        reset.complete_reset(token, new_password(), ctx=CTX)
    assert reset.resolve_reset_link(token) == customer


def test_reset_clears_the_login_lockout(customer: User) -> None:
    for _ in range(ACCOUNT_LOCKOUT.free_attempts + 1):
        record_failed_login(customer.email, IP)
    assert login_retry_after(customer.email, None)
    assert Throttle.objects.filter(key__startswith=ACCOUNT_KEY_PREFIX).exists()
    request_link(customer.email)  # a locked account may still ask for a reset link
    assert len(sent_mails()) == 1
    token = issued_link(customer)
    reset.complete_reset(token, new_password(), ctx=CTX)
    assert not login_retry_after(customer.email, None)


def test_confirm_rate_limit_is_per_ip() -> None:
    with override_settings(PASSWORD_RESET_IP_LIMIT=1):
        assert not reset.confirm_retry_after(IP)
        assert reset.confirm_retry_after(IP)


def test_a_spent_nonce_refuses_a_link_whose_password_did_not_change(customer: User) -> None:
    token = issued_link(customer)
    nonce = check_action_token(token).claims.nonce  # type: ignore[union-attr]
    assert check_action_token(token).refusal is None
    ActionLinkUse.objects.create(
        nonce_digest=action_nonce_digest(nonce),
        purpose=reset.PURPOSE,
        object_key=str(customer.public_id),
        user=customer,
    )
    assert check_action_token(token).refusal == "used"
    assert reset.resolve_reset_link(token) is None


def test_spend_session_free_link_refuses_other_kinds_of_link(customer: User) -> None:
    sign_in_token = issue_action_token(
        purpose=reset.PURPOSE,
        object_key=str(customer.public_id),
        recipient=customer,
        version=reset.LINK_VERSION,
    )
    sign_in_check = check_action_token(sign_in_token)
    assert sign_in_check.refusal is None
    # The same valid check under a sign-in purpose (not session-free): refused, nothing spent.
    sign_in_purpose = replace(
        services._ACTION_PURPOSES[reset.PURPOSE], session_free=False, link_path=None
    )
    with (
        mock.patch.dict(services._ACTION_PURPOSES, {reset.PURPOSE: sign_in_purpose}),
        pytest.raises(ActionLinkSpent),
    ):
        spend_session_free_link(sign_in_check, ctx=CTX)
    # An email-bound check has no user: refused too.
    services.register_action_purpose(
        services.ActionPurpose(
            name="tests.bound",
            version_of=lambda key: "1",
            url_of=lambda key: "/x/",
            email_of=lambda key: "legal@example.com",
        )
    )
    try:
        bound = check_action_token(
            issue_action_token(purpose="tests.bound", object_key="k", version="1")
        )
    finally:
        services._ACTION_PURPOSES.pop("tests.bound", None)
    assert bound.refusal is None
    assert bound.email_bound
    with pytest.raises(ActionLinkSpent):
        spend_session_free_link(bound, ctx=CTX)
    assert not ActionLinkUse.objects.exists()


def test_the_mail_lifetime_follows_the_setting_after_startup(customer: User) -> None:
    with override_settings(PASSWORD_RESET_TIMEOUT=600):
        token = issued_link(customer)
    claims = check_action_token(token).claims
    assert claims is not None
    assert claims.expires_at - time.time() <= 600 + 2
    assert reset.resolve_reset_link(token, now=time.time() + 700) is None


def test_a_refusal_found_under_the_lock_is_audited(customer: User, password: str) -> None:
    token = issued_link(customer)
    nonce = check_action_token(token).claims.nonce  # type: ignore[union-attr]
    real_usable = reset._usable
    calls: list[int] = []

    def usable_then_spent(tok: str, now: float | None) -> object:
        calls.append(1)
        if len(calls) == 2:  # the re-check under the lock: another request spent it meanwhile
            ActionLinkUse.objects.create(
                nonce_digest=action_nonce_digest(nonce),
                purpose=reset.PURPOSE,
                object_key=str(customer.public_id),
                user=customer,
            )
        return real_usable(tok, now)

    with (
        mock.patch.object(reset, "_usable", usable_then_spent),
        pytest.raises(reset.InvalidResetLink),
    ):
        reset.complete_reset(token, new_password(), ctx=CTX)
    customer.refresh_from_db()
    assert customer.check_password(password)
    reasons = [
        (row.after or {})["reason"]
        for row in AuditLog.objects.filter(action="accounts.action_link.refused")
    ]
    assert reasons == ["used"]


def test_a_race_loser_whose_winner_rolled_back_still_has_an_audit_reason(
    customer: User, password: str
) -> None:
    token = issued_link(customer)
    with (
        mock.patch.object(reset, "spend_session_free_link", side_effect=ActionLinkSpent("used")),
        pytest.raises(reset.InvalidResetLink),
    ):
        reset.complete_reset(token, new_password(), ctx=CTX)
    customer.refresh_from_db()
    assert customer.check_password(password)
    assert not ActionLinkUse.objects.exists()
    reasons = [
        (row.after or {})["reason"]
        for row in AuditLog.objects.filter(action="accounts.action_link.refused")
    ]
    assert reasons == ["used"]

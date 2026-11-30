"""CORE.33 (1/2): the customer password reset service.

A reset link (Django's `PasswordResetTokenGenerator`) works once and expires, an unknown email
gets the same answer as a known one, every session of the user ends, and every step is audited.
"""

import datetime as dt
import secrets
from unittest import mock

import pytest
from django.core.exceptions import ValidationError
from django.test import Client, override_settings

from apps.accounts import password_reset as reset
from apps.accounts.models import User, UserSession
from apps.accounts.services import (
    ACCOUNT_KEY_PREFIX,
    ACCOUNT_LOCKOUT,
    UNKNOWN_ACCOUNT,
    login_retry_after,
    record_failed_login,
)
from apps.accounts.tests.factories import UserFactory
from apps.core.audit import AuditContext
from apps.core.models import AuditLog, OutboxEmail, Throttle

pytestmark = pytest.mark.django_db

IP = "203.0.113.9"
CTX = AuditContext(actor_label="anonymous", source=AuditLog.Source.SYSTEM, ip=IP)


def link_for(uidb64: str, token: str) -> str:
    return f"https://shop.example/reset/{uidb64}/{token}/"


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
    reset.request_password_reset(email, ip=ip, ctx=CTX, link_for=link_for)


def issued_link(user: User) -> tuple[str, str]:
    return reset.reset_token_for(user)


def sent_mails() -> list[OutboxEmail]:
    return list(OutboxEmail.objects.filter(template_key=reset.RESET_EMAIL_TEMPLATE))


def new_password() -> str:
    return secrets.token_urlsafe(18)


def test_known_email_queues_one_mail_with_a_usable_link(customer: User) -> None:
    request_link("Rider@Example.com ")
    (mail,) = sent_mails()
    assert mail.recipient == customer.email
    uid, token = reset.reset_token_for(customer)
    assert reset.resolve_reset_link(uid, token) == customer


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
    uid, token = issued_link(customer)
    later = dt.datetime.now() + dt.timedelta(seconds=reset.reset_lifetime_seconds() + 5)
    with mock.patch(
        "django.contrib.auth.tokens.PasswordResetTokenGenerator._now", return_value=later
    ):
        assert reset.resolve_reset_link(uid, token) is None
        with pytest.raises(reset.InvalidResetLink):
            reset.complete_reset(uid, token, new_password(), ctx=CTX)


def test_link_works_once(customer: User) -> None:
    uid, token = issued_link(customer)
    fresh = new_password()
    reset.complete_reset(uid, token, fresh, ctx=CTX)
    customer.refresh_from_db()
    assert customer.check_password(fresh)
    assert reset.resolve_reset_link(uid, token) is None
    with pytest.raises(reset.InvalidResetLink):
        reset.complete_reset(uid, token, new_password(), ctx=CTX)
    customer.refresh_from_db()
    assert customer.check_password(fresh)


def test_link_dies_after_another_password_change(customer: User) -> None:
    uid, token = issued_link(customer)
    customer.set_password(new_password())
    customer.save()
    assert reset.resolve_reset_link(uid, token) is None
    with pytest.raises(reset.InvalidResetLink):
        reset.complete_reset(uid, token, new_password(), ctx=CTX)


@pytest.mark.parametrize("uid", ["", "!!", "MQ", "not-base64-%%"])
def test_garbage_links_are_refused_the_same_way(customer: User, uid: str) -> None:
    _, token = issued_link(customer)
    assert reset.resolve_reset_link(uid, token) is None
    assert reset.resolve_reset_link(issued_link(customer)[0], "x" * 5000) is None
    with pytest.raises(reset.InvalidResetLink):
        reset.complete_reset(uid, token, new_password(), ctx=CTX)


def test_another_users_token_is_refused(customer: User) -> None:
    other = UserFactory.create()
    uid, _ = issued_link(customer)
    _, other_token = issued_link(other)
    assert reset.resolve_reset_link(uid, other_token) is None


def test_inactive_user_cannot_complete(customer: User) -> None:
    uid, token = issued_link(customer)
    customer.is_active = False
    customer.save()
    assert reset.resolve_reset_link(uid, token) is None


def test_every_session_of_the_user_ends(customer: User, password: str) -> None:
    clients = [Client(), Client()]
    for client in clients:
        assert client.login(username=customer.email, password=password)
    bystander = UserFactory.create(password=password)
    other = Client()
    assert other.login(username=bystander.email, password=password)
    assert UserSession.objects.filter(user=customer).count() == 2
    customer.refresh_from_db()  # the logins moved last_login, which the token hashes
    uid, token = issued_link(customer)
    reset.complete_reset(uid, token, new_password(), ctx=CTX)
    assert not UserSession.objects.filter(user=customer).exists()
    for client in clients:
        assert "_auth_user_id" not in client.session
    assert UserSession.objects.filter(user=bystander).count() == 1


def test_completion_is_audited_without_secrets(customer: User) -> None:
    uid, token = issued_link(customer)
    fresh = new_password()
    reset.complete_reset(uid, token, fresh, ctx=CTX)
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert reset.RESET_COMPLETED in actions
    assert "accounts.sessions.ended" in actions
    dump = " ".join(str(row.__dict__) for row in AuditLog.objects.all())
    assert fresh not in dump
    assert token not in dump


def test_weak_password_changes_nothing_and_keeps_the_link(customer: User) -> None:
    uid, token = issued_link(customer)
    before = customer.password
    with pytest.raises(ValidationError):
        reset.complete_reset(uid, token, "short", ctx=CTX)
    customer.refresh_from_db()
    assert customer.password == before
    assert reset.resolve_reset_link(uid, token) == customer


def test_breached_password_is_refused(customer: User) -> None:
    uid, token = issued_link(customer)
    with (
        mock.patch("apps.accounts.breach.password_is_breached", return_value=True),
        pytest.raises(ValidationError),
    ):
        reset.complete_reset(uid, token, new_password(), ctx=CTX)
    assert reset.resolve_reset_link(uid, token) == customer


def test_reset_clears_the_login_lockout(customer: User) -> None:
    for _ in range(ACCOUNT_LOCKOUT.free_attempts + 1):
        record_failed_login(customer.email, IP)
    assert login_retry_after(customer.email, None)
    assert Throttle.objects.filter(key__startswith=ACCOUNT_KEY_PREFIX).exists()
    request_link(customer.email)  # a locked account may still ask for a reset link
    assert len(sent_mails()) == 1
    uid, token = issued_link(customer)
    reset.complete_reset(uid, token, new_password(), ctx=CTX)
    assert not login_retry_after(customer.email, None)


def test_confirm_rate_limit_is_per_ip() -> None:
    with override_settings(PASSWORD_RESET_IP_LIMIT=1):
        assert not reset.confirm_retry_after(IP)
        assert reset.confirm_retry_after(IP)

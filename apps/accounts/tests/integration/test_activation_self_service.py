"""CORE.19 (2/4): the self-service activation path.

Done when (spec 02, CORE.19): a non-activated account that asks for a link (the activation page,
"forgot password" or a failed sign-in) gets a CORE.15 link at once; an unknown address gets the
same response; a fourth request for one account within an hour sends no link and gets the same
neutral answer, and so does a request over the per-IP limit; the link works once and expires;
everything is audited, never with an address or a token. Language-agnostic: no UI text matched.
"""

import re
import secrets
import time
from collections.abc import Iterator
from unittest import mock

import pytest
from django.conf import settings
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts import activation
from apps.accounts import activation_self_service as selfserve
from apps.accounts.models import ActionLinkUse, User
from apps.accounts.services import check_action_token, issue_action_token
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.fakes import FakeCaptchaVerifier
from apps.core.audit import AuditContext
from apps.core.models import AuditLog, OutboxEmail, Throttle
from apps.core.tasks import list_jobs

pytestmark = pytest.mark.django_db

IP = "203.0.113.7"
CTX = AuditContext(actor_label="anonymous", source=AuditLog.Source.SYSTEM, ip=IP)
CAPTCHA_ON = {
    "CAPTCHA_ENABLED": True,
    "CAPTCHA_VERIFIER": "apps.accounts.tests.fakes.FakeCaptchaVerifier",
    "TURNSTILE_SITE_KEY": "test-site-key-" + secrets.token_hex(4),
}


@pytest.fixture(autouse=True)
def _no_breach_lookup() -> Iterator[None]:
    DELIVERED.clear()
    with mock.patch("apps.accounts.breach.password_is_breached", return_value=False):
        yield


def pending(email: str = "rider@example.com") -> User:
    """An account as the migration loads it: no usable password."""
    user = UserFactory.create(email=email)
    user.set_unusable_password()
    user.save()
    return user


DELIVERED: set[int] = set()


def run_jobs() -> None:
    """Deliver each queued request once, like a worker."""
    for job in list_jobs(selfserve.JOB):
        if job.id not in DELIVERED:
            DELIVERED.add(job.id)
            selfserve.deliver_activation_request(**job.task_kwargs)


def link_mails() -> list[OutboxEmail]:
    return list(OutboxEmail.objects.filter(template_key=activation.LINK_TEMPLATE))


def token_from_mail() -> str:
    mail = OutboxEmail.objects.filter(template_key=activation.LINK_TEMPLATE).last()
    if mail is None:
        return ""
    match = re.fullmatch(
        r"https?://[^/]+/account/activate/([^/]+)/", mail.context_data["action_url"]
    )
    assert match
    return match.group(1)


def ask(email: str, *, client: Client | None = None) -> str:
    """Ask on the page, run the job, and return the token (or "" when no mail went out)."""
    (client or Client()).post(reverse("account_activation:request"), {"email": email})
    run_jobs()
    return token_from_mail()


def open_link(client: Client, token: str) -> None:
    response = client.get(reverse("account_activation:link", args=[token]))
    assert response.status_code == 302
    assert response["Location"] == reverse("account_activation:set")


def assert_private(response: object, policy: str = "same-origin") -> None:
    headers = response.headers  # type: ignore[attr-defined]
    assert headers["Referrer-Policy"] == policy
    assert "no-store" in headers["Cache-Control"]
    assert "noindex" in headers["X-Robots-Tag"]


def test_the_route_is_the_path_the_mail_opens() -> None:
    assert reverse("account_activation:link", args=["T"]) == activation.LINK_PATH.format(token="T")
    assert reverse("account_activation:request") == activation.REQUEST_PATH


def test_the_activation_link_never_signs_in_through_continue() -> None:
    member = pending("member@example.com")  # no second factor yet, as an imported member
    token = issue_action_token(
        purpose=activation.PURPOSE,
        object_key=str(member.public_id),
        recipient=member,
        version=activation.LINK_VERSION,
    )
    response = Client().post(reverse("action_link:continue"), {"token": token})
    assert response.status_code == 302
    assert "_auth_user_id" not in response.wsgi_request.session


def test_happy_path_request_link_set_password_then_sign_in_page() -> None:
    user = pending()
    client = Client()
    response = client.post(reverse("account_activation:request"), {"email": user.email})
    assert response.status_code == 302
    assert response["Location"] == reverse("account_activation:sent")
    assert_private(response)
    run_jobs()
    token = token_from_mail()
    open_link(client, token)
    page = client.get(reverse("account_activation:set"))
    assert page.status_code == 200
    assert_private(page)
    assert token not in page.content.decode()
    assert page.content.decode().count('type="password"') == 2
    chosen = secrets.token_urlsafe(18)
    done = client.post(
        reverse("account_activation:set"), {"new_password1": chosen, "new_password2": chosen}
    )
    assert done.status_code == 302
    assert done["Location"] == reverse("login")
    assert "_auth_user_id" not in client.session
    user.refresh_from_db()
    assert user.check_password(chosen)
    assert ActionLinkUse.objects.filter(purpose=activation.PURPOSE, user=user).count() == 1
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert {selfserve.REQUESTED, selfserve.COMPLETED, "accounts.action_link.sent"} <= actions
    assert "accounts.action_link.used" in actions


def test_an_expired_link_is_refused_with_the_same_page() -> None:
    user = pending()
    token = ask(user.email)
    other = Client().get(reverse("account_activation:link", args=["x" * 60]))
    with mock.patch("time.time", return_value=time.time() + settings.ACTION_LINK_MAX_AGE + 60):
        expired = Client().get(reverse("account_activation:link", args=[token]))
    assert expired.status_code == other.status_code == 403
    assert_private(expired, "no-referrer")
    assert token not in expired.content.decode()
    assert (
        selfserve.resolve_link(token, now=time.time() + settings.ACTION_LINK_MAX_AGE + 60) is None
    )
    assert selfserve.resolve_link(token) == user


def test_a_link_works_once() -> None:
    user = pending()
    token = ask(user.email)
    client = Client()
    open_link(client, token)
    chosen = secrets.token_urlsafe(18)
    form = {"new_password1": chosen, "new_password2": chosen}
    assert client.post(reverse("account_activation:set"), form).status_code == 302
    assert Client().get(reverse("account_activation:link", args=[token])).status_code == 403
    assert client.get(reverse("account_activation:set")).status_code == 403
    assert ActionLinkUse.objects.filter(purpose=activation.PURPOSE).count() == 1
    with pytest.raises(selfserve.InvalidActivationLink):
        selfserve.complete_activation(token, secrets.token_urlsafe(18), ctx=CTX)
    assert check_action_token(token).refusal is not None
    assert AuditLog.objects.filter(action="accounts.action_link.refused").exists()


def test_a_newer_link_revokes_the_older_and_a_password_change_kills_both() -> None:
    user = pending()
    first = ask(user.email)
    second = ask(user.email)
    assert selfserve.resolve_link(first) is None
    assert selfserve.resolve_link(second) == user
    user.set_password(secrets.token_urlsafe(18))
    user.save()
    assert selfserve.resolve_link(second) is None


def test_every_address_gets_the_same_neutral_answer_and_cost() -> None:
    known = pending()
    active = UserFactory.create(email="active@example.com", password=secrets.token_urlsafe(16))
    staff = UserFactory.create(email="boss@example.com", staff=True)
    answers = []
    queries = []
    Client().post(reverse("account_activation:request"), {"email": "warmup@example.com"})
    for email in (known.email, "nobody@example.com", active.email, staff.email):
        with CaptureQueriesContext(connection) as captured:
            response = Client().post(reverse("account_activation:request"), {"email": email})
        answers.append((response.status_code, response["Location"], response.content))
        queries.append(len(captured))
        assert_private(response)
    assert len(set(answers)) == 1
    assert len(set(queries)) == 1
    run_jobs()
    assert len(link_mails()) == 1  # only the not-yet-activated account
    rows = AuditLog.objects.filter(action=selfserve.REQUESTED)
    assert rows.count() == 5  # the four above and the warm-up
    assert "nobody@example.com" not in str(list(AuditLog.objects.values_list("after", flat=True)))


def test_the_sent_page_is_neutral_and_static() -> None:
    page = Client().get(reverse("account_activation:sent"))
    assert page.status_code == 200
    assert_private(page)


def test_a_fourth_request_in_an_hour_sends_nothing_and_answers_alike() -> None:
    user = pending()
    for _ in range(3):
        ask(user.email)
    assert len(link_mails()) == 3
    before = Client().post(reverse("account_activation:request"), {"email": "x@example.com"})
    fourth = Client().post(reverse("account_activation:request"), {"email": user.email})
    run_jobs()
    assert len(link_mails()) == 3
    assert (fourth.status_code, fourth["Location"]) == (before.status_code, before["Location"])
    assert AuditLog.objects.filter(action=selfserve.REQUESTED).count() == 5


def test_the_address_limit_is_per_typed_address_so_unknown_ones_are_limited_alike() -> None:
    for _ in range(4):
        Client().post(reverse("account_activation:request"), {"email": "ghost@example.com"})
    run_jobs()
    assert Throttle.objects.filter(key__startswith="activation:email:").exists()


@override_settings(ACTIVATION_IP_LIMIT=1)
def test_the_ip_limit_answers_429_with_retry_after() -> None:
    url = reverse("account_activation:request")
    assert Client().post(url, {"email": "a@example.com"}).status_code == 302
    response = Client().post(url, {"email": "a@example.com"})
    assert response.status_code == 429
    assert int(response["Retry-After"]) >= 1
    assert_private(response)


@override_settings(ACTIVATION_IP_LIMIT=1)
def test_the_confirm_post_has_its_own_ip_limit() -> None:
    user = pending()
    token = ask(user.email)
    client = Client()
    open_link(client, token)
    chosen = secrets.token_urlsafe(18)
    form = {"new_password1": chosen, "new_password2": "different"}
    assert client.post(reverse("account_activation:set"), form).status_code == 200
    assert client.post(reverse("account_activation:set"), form).status_code == 429


def test_the_posts_need_csrf() -> None:
    strict = Client(enforce_csrf_checks=True)
    assert strict.post(reverse("account_activation:request"), {"email": "a@b.c"}).status_code == 403
    assert strict.post(reverse("account_activation:set"), {}).status_code == 403
    assert not list_jobs(selfserve.JOB)


@override_settings(**CAPTCHA_ON)
def test_the_request_needs_the_captcha_when_enabled() -> None:
    FakeCaptchaVerifier.reset()
    url = reverse("account_activation:request")
    assert 'class="cf-turnstile"' in Client().get(url).content.decode()
    assert Client().post(url, {"email": "a@example.com"}).status_code == 400
    ok = Client().post(
        url, {"email": "a@example.com", "cf-turnstile-response": FakeCaptchaVerifier.VALID_TOKEN}
    )
    assert ok.status_code == 302
    FakeCaptchaVerifier.reset()


def test_a_privileged_account_gets_no_link_and_a_promotion_kills_a_link() -> None:
    staff = UserFactory.create(email="boss@example.com", staff=True)
    staff.set_unusable_password()
    staff.save()
    assert ask(staff.email) == ""
    row = AuditLog.objects.get(action=selfserve.REQUESTED)
    assert row.after == {"eligible": False}
    user = pending("promoted@example.com")
    token = ask(user.email)
    user.is_staff = True
    user.save()
    assert selfserve.resolve_link(token) is None
    assert Client().get(reverse("account_activation:link", args=[token])).status_code == 403


def test_a_link_is_bound_to_its_account_and_never_touches_another() -> None:
    mine, theirs = pending("mine@example.com"), pending("theirs@example.com")
    token = ask(mine.email)
    client = Client()
    open_link(client, token)
    chosen = secrets.token_urlsafe(18)
    client.post(
        reverse("account_activation:set"), {"new_password1": chosen, "new_password2": chosen}
    )
    mine.refresh_from_db()
    theirs.refresh_from_db()
    assert mine.has_usable_password()
    assert not theirs.has_usable_password()
    assert selfserve.resolve_link(ask(theirs.email)) == theirs


def test_every_refusal_is_one_page() -> None:
    bodies = set()
    for response in (
        Client().get(reverse("account_activation:link", args=["x" * 60])),
        Client().get(reverse("account_activation:set")),
    ):
        assert response.status_code == 403
        assert_private(response, "no-referrer")
        match = re.search(r"<main.*</main>", response.content.decode(), re.S)
        assert match
        bodies.add(match.group(0))
    assert len(bodies) == 1


def test_a_refused_password_keeps_the_link() -> None:
    user = pending()
    token = ask(user.email)
    client = Client()
    open_link(client, token)
    with mock.patch("apps.accounts.breach.password_is_breached", return_value=True):
        chosen = secrets.token_urlsafe(18)
        response = client.post(
            reverse("account_activation:set"), {"new_password1": chosen, "new_password2": chosen}
        )
    assert response.status_code == 200
    assert selfserve.resolve_link(token) == user


def test_a_scanner_prefetch_spends_nothing() -> None:
    user = pending()
    token = ask(user.email)
    for _ in range(3):
        open_link(Client(), token)
    assert selfserve.resolve_link(token) == user


def test_forgot_password_of_a_non_activated_account_sends_the_activation_link() -> None:
    user = pending()
    Client().post(reverse("account_recovery:reset"), {"email": user.email})
    for job in list_jobs("accounts.send_password_reset"):
        from apps.accounts import password_reset

        password_reset.deliver_reset_request(**job.task_kwargs)
    assert len(link_mails()) == 1
    assert not OutboxEmail.objects.filter(template_key="accounts.password_reset").exists()


def test_a_failed_sign_in_of_a_non_activated_account_sends_the_link_at_once() -> None:
    user = pending()
    Client().post(reverse("login"), {"username": user.email, "password": "wrong-" + IP})
    run_jobs()
    assert len(link_mails()) == 1


def test_the_token_never_reaches_a_log_line_or_the_login_page(
    caplog: pytest.LogCaptureFixture,
) -> None:
    token = ask(pending().email)
    with caplog.at_level("WARNING"):
        Client().get(reverse("account_activation:link", args=["x" * 60]))
    page = Client().get(reverse("login"), {"next": f"/account/activate/{token}/"})
    assert token not in page.content.decode()
    from mpmv.log_redaction import redact_secret_paths

    assert token not in redact_secret_paths(f"Forbidden: /account/activate/{token}/")


def test_forgot_password_counts_against_the_same_three_an_hour() -> None:
    from apps.accounts import password_reset

    user = pending()
    for _ in range(3):
        ask(user.email)
    done: set[int] = set()
    for _ in range(3):
        Client().post(reverse("account_recovery:reset"), {"email": user.email})
        for job in list_jobs("accounts.send_password_reset"):
            if job.id not in done:
                done.add(job.id)
                password_reset.deliver_reset_request(**job.task_kwargs)
    assert len(link_mails()) == 3
    rows = AuditLog.objects.filter(action="accounts.password_reset.requested")
    assert [r.after for r in rows.order_by("id")] == [{"eligible": False}] * 3  # throttled


def failed_login(client: Client, email: str, **extra: str) -> None:
    client.post(
        reverse("login"), {"username": email, "password": "wrong-" + secrets.token_hex(4), **extra}
    )


@override_settings(**CAPTCHA_ON)
def test_a_login_refused_by_the_captcha_queues_no_activation_job() -> None:
    FakeCaptchaVerifier.reset()
    user = pending()
    for _ in range(4):  # a fifth failure would lock the account (5 free attempts)
        failed_login(Client(), user.email)  # no captcha token
    assert not list_jobs(selfserve.JOB)
    fresh_ip = Client(REMOTE_ADDR="198.51.100.9")  # the refused attempts may have locked the first
    failed_login(fresh_ip, user.email, **{"cf-turnstile-response": FakeCaptchaVerifier.VALID_TOKEN})
    assert len(list_jobs(selfserve.JOB)) == 1
    FakeCaptchaVerifier.reset()


@override_settings(ACTIVATION_IP_LIMIT=1)
def test_the_failed_login_hook_counts_against_the_activation_ip_limit() -> None:
    user = pending()
    for _ in range(3):
        failed_login(Client(), user.email)
    assert len(list_jobs(selfserve.JOB)) == 1


def test_the_pages_answer_the_wrong_method_with_405() -> None:
    assert Client().post(reverse("account_activation:sent")).status_code == 405
    assert Client().delete(reverse("account_activation:request")).status_code == 405
    assert Client().post(reverse("account_activation:link", args=["T"])).status_code == 405

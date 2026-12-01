"""CORE.33 (2/2): the customer password reset pages.

Done when (spec 02): the request page answers every address alike, the link works once and then
leads to a token-free set page, the set page never signs anyone in and ends every session, a
refusal looks the same whatever its reason, and the pages leak nothing (Referrer-Policy, no cache,
no URL in the HTML). Language-agnostic: no UI text is matched.
"""

import re
import secrets
from collections.abc import Iterator
from unittest import mock

import pytest
from django.conf import settings
from django.contrib.messages import get_messages
from django.test import Client, override_settings
from django.urls import reverse

from apps.accounts import password_reset as reset
from apps.accounts.models import User, UserSession
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.fakes import FakeCaptchaVerifier
from apps.core.models import OutboxEmail
from apps.core.tasks import list_jobs

pytestmark = pytest.mark.django_db

JOB = "accounts.send_password_reset"
CAPTCHA_ON = {
    "CAPTCHA_ENABLED": True,
    "CAPTCHA_VERIFIER": "apps.accounts.tests.fakes.FakeCaptchaVerifier",
    "TURNSTILE_SITE_KEY": "test-site-key-" + secrets.token_hex(4),
}


@pytest.fixture(autouse=True)
def _no_breach_lookup() -> Iterator[None]:
    with mock.patch("apps.accounts.breach.password_is_breached", return_value=False):
        yield


@pytest.fixture
def customer() -> User:
    return UserFactory.create(email="rider@example.com", password=secrets.token_urlsafe(16))


def run_jobs() -> None:
    for job in list_jobs(JOB):
        reset.deliver_reset_request(**job.task_kwargs)


def link_token(user: User) -> str:
    """Ask for a link through the page, run the queued job, read the token from the mail."""
    Client().post(reverse("password:reset"), {"email": user.email})
    run_jobs()
    url = OutboxEmail.objects.filter(template_key=reset.RESET_EMAIL_TEMPLATE).last()
    assert url is not None
    match = re.fullmatch(
        r"https?://[^/]+/account/password/reset/([^/]+)/", url.context_data["action_url"]
    )
    assert match
    return match.group(1)


def open_link(client: Client, token: str) -> None:
    response = client.get(reverse("password:reset_link", args=[token]))
    assert response.status_code == 302


def assert_private(response: object, policy: str = "same-origin") -> None:
    """Never cached or indexed; `no-referrer` where the URL holds the token, else `same-origin`
    (a POST under `no-referrer` sends `Origin: null` and fails CSRF)."""
    headers = response.headers  # type: ignore[attr-defined]
    assert headers["Referrer-Policy"] == policy
    assert "no-store" in headers["Cache-Control"]
    assert "noindex" in headers["X-Robots-Tag"]


def test_the_route_is_the_path_the_mail_opens() -> None:
    assert reverse("password:reset_link", args=["TOKEN"]) == reset.RESET_LINK_PATH.format(
        token="TOKEN"
    )
    assert reverse("password:reset") == reset.REQUEST_PATH  # where a refused link leads


def test_the_request_page_renders_without_the_current_url(client: Client) -> None:
    response = client.get(
        reverse("password:reset"),
        {"next": "/evil/next/"},
        HTTP_REFERER="https://elsewhere.example/secret-path",
    )
    assert response.status_code == 200
    assert_private(response)
    html = response.content.decode()
    assert "/evil/next/" not in html
    assert "elsewhere.example" not in html
    assert 'type="email"' in html


def test_every_address_gets_the_same_neutral_answer(client: Client, customer: User) -> None:
    staff = UserFactory.create(email="boss@example.com", staff=True)
    answers = []
    for email in (customer.email, "nobody@example.com", staff.email):
        response = Client().post(reverse("password:reset"), {"email": email})
        answers.append((response.status_code, response["Location"]))
        assert_private(response)
    assert len(set(answers)) == 1
    assert answers[0][1] == reverse("password:reset_sent")
    page = client.get(reverse("password:reset_sent"))
    assert page.status_code == 200
    assert_private(page)
    run_jobs()
    assert OutboxEmail.objects.filter(template_key=reset.RESET_EMAIL_TEMPLATE).count() == 1


def test_the_request_post_needs_csrf(customer: User) -> None:
    strict = Client(enforce_csrf_checks=True)
    response = strict.post(reverse("password:reset"), {"email": customer.email})
    assert response.status_code == 403
    assert not list_jobs(JOB)


@override_settings(PASSWORD_RESET_IP_LIMIT=1)
def test_the_ip_wait_answers_429_with_retry_after(client: Client, customer: User) -> None:
    url = reverse("password:reset")
    assert client.post(url, {"email": customer.email}).status_code == 302
    response = client.post(url, {"email": customer.email})
    assert response.status_code == 429
    assert int(response["Retry-After"]) >= 1
    assert_private(response)


@override_settings(**CAPTCHA_ON)
def test_the_request_needs_the_captcha_when_enabled(client: Client, customer: User) -> None:
    FakeCaptchaVerifier.reset()
    url = reverse("password:reset")
    assert 'class="cf-turnstile"' in client.get(url).content.decode()
    assert client.post(url, {"email": customer.email}).status_code == 400
    ok = client.post(
        url, {"email": customer.email, "cf-turnstile-response": FakeCaptchaVerifier.VALID_TOKEN}
    )
    assert ok.status_code == 302
    FakeCaptchaVerifier.reset()


@override_settings(ALLOWED_HOSTS=["*"])
def test_a_forged_host_header_does_not_reach_the_mail(customer: User) -> None:
    Client().post(reverse("password:reset"), {"email": customer.email}, HTTP_HOST="evil.example")
    run_jobs()
    mail = OutboxEmail.objects.get(template_key=reset.RESET_EMAIL_TEMPLATE)
    assert mail.context_data["action_url"].startswith(settings.SITE_BASE_URL)


def test_the_link_moves_the_token_into_the_session_and_leaves_the_url(
    client: Client, customer: User
) -> None:
    token = link_token(customer)
    response = client.get(reverse("password:reset_link", args=[token]))
    assert response.status_code == 302
    assert response["Location"] == reverse("password:reset_set")
    assert token not in response["Location"]
    assert_private(response, "no-referrer")
    page = client.get(response["Location"])
    assert page.status_code == 200
    assert_private(page)
    assert token not in page.content.decode()
    assert page.content.decode().count('type="password"') == 2


def test_a_scanner_prefetch_spends_nothing(client: Client, customer: User) -> None:
    token = link_token(customer)
    for _ in range(3):
        open_link(Client(), token)
    assert reset.resolve_reset_link(token) == customer


def test_every_refusal_is_the_same_page(client: Client, customer: User) -> None:
    staff = UserFactory.create(email="boss@example.com", staff=True)
    stale = link_token(customer)
    link_token(customer)  # a newer link revokes the older one
    forged = reset.RESET_LINK_PATH.format(token="x" * 60)
    answers = {
        "revoked": client.get(reverse("password:reset_link", args=[stale])),
        "forged": client.get(forged),
        "no link in the session": Client().get(reverse("password:reset_set")),
        "staff": client.get(reverse("password:reset_link", args=[str(staff.public_id)])),
    }
    bodies = set()
    for name, response in answers.items():
        assert response.status_code == 403, name
        assert_private(response, "no-referrer")
        bodies.add(re.search(r"<main.*</main>", response.content.decode(), re.S).group(0))  # type: ignore[union-attr]
    assert len(bodies) == 1


def test_setting_the_password_never_signs_in_and_the_link_works_once(
    client: Client, customer: User
) -> None:
    token = link_token(customer)
    open_link(client, token)
    chosen = secrets.token_urlsafe(18)
    response = client.post(
        reverse("password:reset_set"), {"new_password1": chosen, "new_password2": chosen}
    )
    assert response.status_code == 302
    assert response["Location"] == reverse("login")
    assert token not in response["Location"]
    assert_private(response)
    assert "_auth_user_id" not in client.session
    assert len(list(get_messages(response.wsgi_request))) == 1
    customer.refresh_from_db()
    assert customer.check_password(chosen)
    # Once: the same link, in a fresh browser or this one, is the refusal page.
    assert Client().get(reverse("password:reset_link", args=[token])).status_code == 403
    assert client.get(reverse("password:reset_set")).status_code == 403


def test_a_refused_password_keeps_the_link(client: Client, customer: User) -> None:
    token = link_token(customer)
    open_link(client, token)
    url = reverse("password:reset_set")
    mismatch = client.post(url, {"new_password1": "a" * 20, "new_password2": "b" * 20})
    assert mismatch.status_code == 200
    short = client.post(url, {"new_password1": "abc", "new_password2": "abc"})
    assert short.status_code == 200
    assert 'aria-invalid="true"' in short.content.decode()
    assert reset.resolve_reset_link(token) == customer
    assert token not in short.content.decode()


def test_a_breached_password_is_refused(client: Client, customer: User) -> None:
    token = link_token(customer)
    open_link(client, token)
    chosen = secrets.token_urlsafe(18)
    with mock.patch("apps.accounts.breach.password_is_breached", return_value=True):
        response = client.post(
            reverse("password:reset_set"), {"new_password1": chosen, "new_password2": chosen}
        )
    assert response.status_code == 200
    assert reset.resolve_reset_link(token) == customer


def test_the_set_post_needs_csrf(customer: User) -> None:
    strict = Client(enforce_csrf_checks=True)
    token = link_token(customer)
    open_link(strict, token)
    chosen = secrets.token_urlsafe(18)
    response = strict.post(
        reverse("password:reset_set"), {"new_password1": chosen, "new_password2": chosen}
    )
    assert response.status_code == 403
    assert reset.resolve_reset_link(token) == customer


@override_settings(PASSWORD_RESET_IP_LIMIT=1)
def test_the_confirm_ip_wait_answers_429(client: Client, customer: User) -> None:
    token = link_token(customer)
    open_link(client, token)
    url = reverse("password:reset_set")
    assert client.post(url, {"new_password1": "a", "new_password2": "b"}).status_code == 200
    response = client.post(url, {"new_password1": "a", "new_password2": "b"})
    assert response.status_code == 429
    assert int(response["Retry-After"]) >= 1


def test_a_signed_in_browser_that_opens_the_link_is_signed_out_by_the_reset(
    customer: User,
) -> None:
    """The reset ends every session of the account, the browser that used the link included."""
    client = Client()
    client.force_login(customer)
    token = link_token(customer)
    open_link(client, token)
    chosen = secrets.token_urlsafe(18)
    response = client.post(
        reverse("password:reset_set"), {"new_password1": chosen, "new_password2": chosen}
    )
    assert response["Location"] == reverse("login")
    assert "_auth_user_id" not in client.session
    assert not UserSession.objects.filter(user=customer).exists()


def test_the_pages_answer_the_wrong_method_with_405(client: Client) -> None:
    assert client.post(reverse("password:reset_sent")).status_code == 405
    assert client.post(reverse("password:reset_link", args=["x"])).status_code == 405
    assert client.delete(reverse("password:reset")).status_code == 405

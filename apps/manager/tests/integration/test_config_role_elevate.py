"""CORE.18 / D-32, owner decision 2026-12-01: the Configuration role can pass the step-up.

Only Configuration (and the owner) edits the configuration pages, and their confirmation is a
step-up (`operator_config`) that needs `core.elevate`. These tests build the user with ONLY the
role group and a passkey, without the `core.elevate` that `verified_login` grants by default, so
the role itself has to carry the right.
"""

import datetime as dt
from typing import Any

import pytest
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.accounts import levels
from apps.accounts.tests.factories import PasskeyDeviceFactory, UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.manager import roles
from apps.trust.models import TrustRules
from apps.trust.tests.factories import TrustRulesFactory

pytestmark = pytest.mark.django_db

NEW = "manager:platform:trust_rule_new"


def login_with_role_only(role: str, level: str = levels.PASSKEY_WINDOW) -> Client:
    user = UserFactory.create(platform_role=role)
    PasskeyDeviceFactory.create(user=user)
    client = Client()
    # No direct core.elevate: the role must give it.
    verified_login(client, user, elevate=False, level=level)
    return client


def payload() -> dict[str, Any]:
    return {
        "orders_tiers": "10, 50, 100",
        "min_order_value": "5.00",
        "withdrawal_window_days": 14,
        "orders_per_buyer_cap": 3,
        "orders_cap_window_days": 365,
        "reviews_stars_from": 5,
        "review_excerpt_length": 200,
        "countries_min_orders": 2,
        "countries_min_buyers": 2,
        "repeat_window_days": 730,
        "repeat_min_gap_days": 7,
        "repeat_shown_from": 3,
        "dispatch_window_days": 90,
        "dispatch_min_orders": 10,
        "dispatch_earn_percent": "92",
        "dispatch_lose_percent": "85",
        "dispute_window_days": 365,
        "dispute_min_orders": 20,
        "dispute_earn_percent": "3",
        "dispute_lose_percent": "4",
        "valid_from": (timezone.now() + dt.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
        "note": "Stricter dispatch",
        "confirm": "1",
    }


@pytest.fixture
def current() -> TrustRules:
    return TrustRulesFactory.create(
        version=1, valid_from=timezone.now() - dt.timedelta(days=30), valid_to=None
    )


def test_a_configuration_only_user_may_elevate_and_confirms_a_trust_rules_change(
    current: TrustRules,
) -> None:
    client = login_with_role_only("config")
    user = client.session["_auth_user_id"]
    assert levels.may_elevate(UserFactory._meta.model.objects.get(pk=user))
    response = client.post(reverse(NEW), payload())
    assert response.status_code == 302
    assert TrustRules.objects.filter(version=2).exists()


def test_a_catalog_user_cannot_pass_the_step_up_or_confirm(current: TrustRules) -> None:
    assert roles.ELEVATE_PERMISSION not in roles.role("catalog").permissions
    client = login_with_role_only("catalog")
    assert client.post(reverse(NEW), payload()).status_code == 404  # not the Configuration section
    assert TrustRules.objects.count() == 1


def test_a_configuration_user_without_a_window_is_refused_until_the_step_up(
    current: TrustRules,
) -> None:
    """The role gives the right to step up, not the step-up itself: with no passkey window and
    no single grant the confirmation writes nothing; one grant lets exactly that POST through."""
    client = login_with_role_only("config", level=levels.NO_WINDOW)
    url = reverse(NEW)
    refused = client.post(url, payload())
    assert refused.status_code == 403
    assert TrustRules.objects.count() == 1

    request = RequestFactory().post(url, payload())
    request.session = client.session
    request.user = UserFactory._meta.model.objects.get(pk=client.session["_auth_user_id"])
    digest = levels.params_digest(request)
    # The role is what lets this user ask for the "Do it once" passkey ceremony (the view checks
    # `may_elevate`); a user without it is refused before any ceremony.
    ask = client.post(
        reverse("levels:once_options"),
        {"action": "operator_config", "digest": digest},
        content_type="application/json",
    )
    assert ask.status_code == 200
    levels.grant_single(request, "operator_config", digest)
    assert client.post(url, payload()).status_code == 302
    assert TrustRules.objects.filter(version=2).exists()

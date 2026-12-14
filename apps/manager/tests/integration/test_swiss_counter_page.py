"""CMP.15 slice 2: the read-only Manager page of the Swiss small-consignment counter.

Configuration and tax, Finance and the platform owner read it; Support, Catalogue and a vendor
member get 404 (CORE.18). Compliance code: needs human review.
"""

import datetime as dt
from decimal import Decimal

import pytest
from django.conf import settings
from django.test import Client
from django.utils import formats, timezone
from django.utils.translation import gettext, override

from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.compliance import engine
from apps.compliance.tests.factories import SwissCounterAlertFactory
from apps.compliance.tests.integration.test_swiss_counter import configure, sell
from apps.core.services import business_tz
from apps.vendors.tests.factories import VendorMemberFactory

pytestmark = pytest.mark.django_db

PAGE = "/manager/platform/swiss-counter/"


def client_for(role: str) -> Client:
    client = Client()
    verified_login(client, UserFactory.create(platform_role=role))
    return client


def localised(text: str) -> str:
    with override(settings.LANGUAGE_CODE):
        return gettext(text)


def chf(amount: str) -> str:
    """The amount as the page renders it: localized in the site language (decimal comma in it)."""
    with override(settings.LANGUAGE_CODE):
        return "CHF " + formats.localize(Decimal(amount))


@pytest.mark.parametrize("role", ["config", "finance", "owner"])
def test_the_tax_and_money_roles_read_the_current_year(role: str) -> None:
    configure(eur_chf_rate=Decimal("1"), valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC))
    now = timezone.now()
    sell("40.00", paid=now - dt.timedelta(minutes=5))
    SwissCounterAlertFactory.create(year=engine.swiss_counter_year(now, business_tz()))
    page = client_for(role).get(PAGE)
    assert page.status_code == 200
    text = page.content.decode()
    assert chf("40.00") in text
    assert chf("100000.00") in text
    assert chf("70000.00") in text  # the alert already sent


def test_without_counter_data_the_page_says_so() -> None:
    page = client_for("owner").get(PAGE)
    assert page.status_code == 200
    assert localised(
        "The counter has no rate data for this year yet. Ask a developer to add it."
    ) in (page.content.decode())


@pytest.mark.parametrize("role", ["support", "catalog"])
def test_other_roles_get_404(role: str) -> None:
    assert client_for(role).get(PAGE).status_code == 404


def test_a_vendor_member_is_refused() -> None:
    client = Client()
    verified_login(client, VendorMemberFactory.create(role="owner").user)
    assert client.get(PAGE).status_code in (403, 404)

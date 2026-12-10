"""CMP.15 slice 2: the nightly job alerts the platform owners and the staff alert address once
per level and year when the Swiss small-consignment counter crosses an alert level."""

import datetime as dt
import logging
from decimal import Decimal

import pytest
from django.conf import settings

from apps.accounts.tests.factories import UserFactory
from apps.compliance import services, tasks
from apps.compliance.models import SwissCounterAlert
from apps.compliance.tests.integration.test_swiss_counter import CTX, configure, sell
from apps.core.mail import html_violations
from apps.core.models import AuditLog, OutboxEmail
from apps.core.tasks import schedules
from apps.core.tests.factories import PlatformOperatorFactory

pytestmark = pytest.mark.django_db

D = Decimal
NOW = dt.datetime(2026, 6, 30, 12, tzinfo=dt.UTC)
MARCH = dt.datetime(2026, 3, 1, 10, tzinfo=dt.UTC)
STAFF = "compliance@platform.example"


@pytest.fixture(autouse=True)
def _setup() -> None:
    PlatformOperatorFactory.create(
        open_ended=True, valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC), compliance_email=STAFF
    )
    # Rate 1 and a CHF 100 threshold keep the amounts readable: a CHF 50 sale is 50%.
    configure(eur_chf_rate=D("1"), threshold_chf=D("100.00"), tax_limit_chf=D("100.00"))


def run() -> list[str]:
    changes = services.send_swiss_counter_alerts(now=NOW, ctx=CTX)
    return [c.key for c in changes.changes]


def test_crossing_70_then_90_sends_one_alert_each_once_a_year() -> None:
    sell("50.00", paid=MARCH)
    assert run() == []
    assert not OutboxEmail.objects.exists()

    sell("25.00", paid=MARCH)  # 75%
    assert run() == ["2026:70"]
    assert list(OutboxEmail.objects.values_list("recipient", flat=True)) == [STAFF]
    assert run() == []  # idempotent

    sell("20.00", paid=MARCH)  # 95%
    assert run() == ["2026:90"]
    assert run() == []
    assert OutboxEmail.objects.count() == 2
    assert set(SwissCounterAlert.objects.values_list("year", "level")) == {(2026, 70), (2026, 90)}
    assert AuditLog.objects.filter(action=services.SWISS_ALERT_SENT).count() == 2


def test_a_jump_past_both_levels_records_both_and_sends_one_email() -> None:
    sell("95.00", paid=MARCH)
    assert run() == ["2026:70", "2026:90"]
    email = OutboxEmail.objects.get()
    assert email.template_key == services.SWISS_ALERT_TEMPLATE
    assert "90%" in email.subject
    assert "CHF 95.00" in email.text_body
    assert html_violations(email.html_body) == []


def test_the_owners_get_it_in_their_language_and_dry_run_sends_nothing() -> None:
    owner = UserFactory.create(platform_role="owner", preferred_language="it")
    UserFactory.create(platform_role="support")
    sell("80.00", paid=MARCH)

    services.send_swiss_counter_alerts(now=NOW, ctx=CTX, dry_run=True)
    assert not OutboxEmail.objects.exists()
    assert not SwissCounterAlert.objects.exists()

    run()
    sent = set(OutboxEmail.objects.values_list("recipient", "language"))
    # The staff address has no profile: it gets the site's default language.
    assert sent == {(owner.email, "it"), (STAFF, settings.LANGUAGE_CODE)}


def test_a_new_year_alerts_again() -> None:
    sell("80.00", paid=MARCH)
    run()
    sell("80.00", paid=dt.datetime(2027, 1, 2, tzinfo=dt.UTC))
    changes = services.send_swiss_counter_alerts(
        now=dt.datetime(2027, 1, 3, tzinfo=dt.UTC), ctx=CTX
    )
    assert [c.key for c in changes.changes] == ["2027:70"]


def test_without_counter_data_the_job_logs_an_error(caplog: pytest.LogCaptureFixture) -> None:
    sell("80.00", paid=dt.datetime(2025, 1, 5, tzinfo=dt.UTC))  # before any counter data
    with caplog.at_level(logging.ERROR, logger="apps.compliance.services"):
        changes = services.send_swiss_counter_alerts(
            now=dt.datetime(2025, 2, 1, tzinfo=dt.UTC), ctx=CTX
        )
    assert changes.is_empty
    assert "Swiss small-consignment counter not computed" in caplog.text


def test_the_job_is_scheduled_nightly_and_runs() -> None:
    assert "compliance.swiss_counter_alerts" in {s.task_name for s in schedules()}
    tasks.swiss_counter_alerts.func(timestamp=0)  # no Swiss sale this year: nothing to send
    assert not OutboxEmail.objects.exists()


def test_swiss_counter_alerts_read_one_year_by_level() -> None:
    for year, level in ((2026, 80), (2025, 50), (2026, 50)):
        SwissCounterAlert.objects.create(
            year=year, level=level, total_chf=D("50.00"), threshold_chf=D("100.00"), sent_at=NOW
        )
    assert [(a.year, a.level) for a in services.swiss_counter_alerts(2026)] == [
        (2026, 50),
        (2026, 80),
    ]
    assert services.swiss_counter_alerts(2024) == []

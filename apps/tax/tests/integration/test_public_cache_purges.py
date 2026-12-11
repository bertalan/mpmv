"""SEO.6 2b: a tax rate or vendor tax profile change purges the public pages."""

from collections.abc import Callable
from typing import Any

import pytest

from apps.core import public_cache
from apps.tax.tests.factories import TaxRateFactory, VendorTaxProfileFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def purges(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []
    monkeypatch.setattr(public_cache, "_listeners", [seen.append])
    return seen


Commit = Callable[..., Any]


def test_a_tax_rate_change_purges(
    purges: list[str], django_capture_on_commit_callbacks: Commit
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        rate = TaxRateFactory.create(open_ended=True)
    assert "tax rate" in purges
    purges.clear()
    with django_capture_on_commit_callbacks(execute=True):
        rate.delete()
    assert purges == ["tax rate"]


# Versioned rows are never saved in place: create, then delete, each purges (SEO.6 2b).
@pytest.mark.parametrize(
    ("factory", "reason"),
    [
        (TaxRateFactory.create, "tax rate"),
        (VendorTaxProfileFactory.create, "vendor tax profile"),
    ],
)
def test_a_create_and_a_delete_purge_each_versioned_model(
    factory: Callable[[], Any],
    reason: str,
    purges: list[str],
    django_capture_on_commit_callbacks: Commit,
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        row = factory()
    assert reason in purges
    purges.clear()
    with django_capture_on_commit_callbacks(execute=True):
        row.delete()
    assert reason in purges

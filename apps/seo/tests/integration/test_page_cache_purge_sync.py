"""SEO.6 2c: the three bulk writes the static guard found purge the public pages after the commit.

`sync_locales` (bulk create), `EventPage.sync_translations` (queryset update) and the event
workflow signal (`update(status=...)` after a workflow step) send no save signal, so only an
explicit `purge_public_pages` drops the cached pages. Each case hears the listener, by reason.
"""

from collections.abc import Callable
from typing import Any

import pytest
from django.conf import settings
from django.contrib.auth.models import Group
from django.test import override_settings
from wagtail.models import (
    GroupApprovalTask,
    Locale,
    Page,
    Workflow,
    WorkflowPage,
    WorkflowTask,
)

from apps.accounts.tests.factories import UserFactory
from apps.cms.services import seed_site, sync_locales
from apps.cms.tests.factories import StandardPageFactory
from apps.core import public_cache
from apps.core.i18n import primary_language
from apps.events.models import EventIndexPage, EventPage
from apps.events.services import sync_event_status
from apps.events.tests.factories import EventPageFactory
from tests.i18n import other_language

pytestmark = pytest.mark.django_db

Commit = Callable[..., Any]


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []
    monkeypatch.setattr(public_cache, "_listeners", [seen.append])
    return seen


def _commit(callbacks: list[Callable[[], None]]) -> None:
    for callback in callbacks:
        callback()


# --- sync_locales

LANGUAGES_PLUS_ONE = [*settings.LANGUAGES, ("pt", "Português")]


@override_settings(LANGUAGES=LANGUAGES_PLUS_ONE)
def test_a_new_locale_purges_after_the_commit_and_nothing_missing_purges_nothing(
    heard: list[str], django_capture_on_commit_callbacks: Commit
) -> None:
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        assert sync_locales() == ["pt"]
        assert heard == []  # not before the commit
    _commit(callbacks)
    assert "locale" in heard
    heard.clear()
    with django_capture_on_commit_callbacks(execute=True):
        assert sync_locales() == []
    assert heard == []


# --- EventPage.sync_translations


def _original_with_translation() -> EventPage:
    seed_site()
    index = EventIndexPage.objects.get(locale__language_code=other_language())
    page: EventPage = EventPageFactory.create(parent=index, located=True)
    page.save_revision().publish()
    page.refresh_from_db()
    page.copy_for_translation(Locale.objects.get(language_code=primary_language()))
    return page


def test_syncing_the_translations_purges_after_the_commit(
    heard: list[str], django_capture_on_commit_callbacks: Commit
) -> None:
    page = _original_with_translation()
    heard.clear()
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        page.sync_translations()
        assert heard == []
    _commit(callbacks)
    assert "event translations" in heard


def test_an_event_without_a_translation_purges_nothing(
    heard: list[str], django_capture_on_commit_callbacks: Commit
) -> None:
    page = EventPageFactory.create()
    heard.clear()
    with django_capture_on_commit_callbacks(execute=True):
        page.sync_translations()
    assert "event translations" not in heard


# --- the workflow signal


def _review(page: Page) -> Any:
    workflow = Workflow.objects.create(name="Review")
    task = GroupApprovalTask.objects.create(name="Review")
    task.groups.add(Group.objects.get_or_create(name="Moderators")[0])
    WorkflowTask.objects.create(workflow=workflow, task=task, sort_order=0)
    WorkflowPage.objects.create(workflow=workflow, page=page.get_parent())
    author = UserFactory.create(platform_staff=True)
    page.save_revision(user=author)
    return workflow, author


def test_a_workflow_step_on_an_event_purges_after_the_commit(
    heard: list[str], django_capture_on_commit_callbacks: Commit
) -> None:
    page = EventPageFactory.create()
    workflow, author = _review(page)
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        workflow.start(page, author)
        assert heard == []
    _commit(callbacks)
    assert "event workflow" in heard


def test_a_workflow_step_on_another_page_does_not_purge_the_event_reason(
    heard: list[str], django_capture_on_commit_callbacks: Commit
) -> None:
    page = StandardPageFactory.create()
    workflow, author = _review(page)
    with django_capture_on_commit_callbacks(execute=True):
        workflow.start(page, author)
    assert "event workflow" not in heard


def test_a_committed_status_sync_alone_purges_nothing(
    heard: list[str], django_capture_on_commit_callbacks: Commit
) -> None:
    """The sync writes the status with `update()` and purges nothing itself: the caller's own
    service (publish, cancel, hide, restore) owns the purge."""
    page = EventPageFactory.create()
    stale = EventPage.Status.DRAFT if page.live else EventPage.Status.PUBLISHED
    EventPage.objects.filter(pk=page.pk).update(status=stale)
    heard.clear()
    with django_capture_on_commit_callbacks(execute=True):
        status = sync_event_status(page)
    assert status != stale
    assert EventPage.objects.get(pk=page.pk).status == status
    assert heard == []

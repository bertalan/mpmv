"""OPS.4: migration cms 0030 gives "Page editors" `change_page` on every event index.

Forward grants exactly `change_page` on each existing `EventIndexPage` and nothing else; reverse
removes exactly those grants (other grants of the group stay); re-running the step is a no-op.
"""

import importlib
from typing import Any

import pytest
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from wagtail.models import Locale, Page

from apps.cms import roles
from apps.cms.models import HomePage
from apps.core.i18n import primary_language
from apps.events.models import EventIndexPage
from apps.events.services import ensure_event_indexes

BEFORE = [("cms", "0029_card_images")]
AFTER = [("cms", "0030_page_editors_event_translations")]


def _grants(apps: Any) -> set[tuple[int, str]]:
    """(page id, permission codename) of every page grant of the Page editors group."""
    rows = apps.get_model("wagtailcore", "GroupPagePermission").objects.filter(
        group__name=roles.PAGE_EDITORS
    )
    return {(row.page_id, row.permission.codename) for row in rows.select_related("permission")}


def _two_languages_with_event_indexes() -> None:
    """The flushed database has no pages: a root and two home pages (two languages), each with
    an event index."""
    ContentType.objects.clear_cache()  # the flush renumbered the content types
    codes = [primary_language(), *(c for c, _n in settings.LANGUAGES if c != primary_language())]
    root = Page.add_root(
        instance=Page(
            title="Root",
            slug="root",
            locale=Locale.objects.get_or_create(language_code=codes[0])[0],
        )
    )
    for code in codes[:2]:
        locale, _ = Locale.objects.get_or_create(language_code=code)
        home = HomePage(title=f"Home {code}", slug=f"home-{code}", locale=locale)
        root.add_child(instance=home)
        home.save_revision().publish()
    ensure_event_indexes()
    assert EventIndexPage.objects.count() >= 2


@pytest.mark.django_db(transaction=True)
def test_the_event_index_grant_is_added_removed_and_idempotent() -> None:
    _two_languages_with_event_indexes()
    index_ids = set(EventIndexPage.objects.values_list("pk", flat=True))
    other_page = Page.objects.exclude(pk__in=index_ids).filter(depth__gt=1).first()
    assert index_ids
    assert other_page is not None

    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE)
    old = executor.loader.project_state(BEFORE).apps
    Group = old.get_model("auth", "Group")
    Permission = old.get_model("auth", "Permission")
    GroupPagePermission = old.get_model("wagtailcore", "GroupPagePermission")
    group, _ = Group.objects.get_or_create(name=roles.PAGE_EDITORS)
    # Start from a clean slate for the grants this step owns, plus one unrelated grant.
    GroupPagePermission.objects.filter(group=group, page_id__in=index_ids).delete()
    page_type, _ = old.get_model("contenttypes", "ContentType").objects.get_or_create(
        app_label="wagtailcore", model="page"
    )
    unrelated, _ = Permission.objects.get_or_create(
        content_type=page_type, codename="change_page", defaults={"name": "Can change page"}
    )
    GroupPagePermission.objects.get_or_create(
        group=group, page_id=other_page.pk, permission=unrelated
    )
    assert _grants(old) == {(other_page.pk, "change_page")}

    executor.loader.build_graph()
    executor.migrate(AFTER)
    new = executor.loader.project_state(AFTER).apps
    expected = {(pk, "change_page") for pk in index_ids} | {(other_page.pk, "change_page")}
    assert _grants(new) == expected

    # Idempotent: a second run adds nothing.
    module = importlib.import_module("apps.cms.migrations.0030_page_editors_event_translations")
    module.grant(new, None)
    assert _grants(new) == expected

    # Reverse removes exactly the event index grants; the unrelated grant stays.
    executor.loader.build_graph()
    executor.migrate(BEFORE)
    back = executor.loader.project_state(BEFORE).apps
    assert _grants(back) == {(other_page.pk, "change_page")}

    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())


@pytest.mark.django_db(transaction=True)
def test_the_step_does_nothing_without_the_page_editors_group() -> None:
    _two_languages_with_event_indexes()
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE)
    old = executor.loader.project_state(BEFORE).apps
    old.get_model("auth", "Group").objects.filter(name=roles.PAGE_EDITORS).delete()
    executor.loader.build_graph()
    executor.migrate(AFTER)
    new = executor.loader.project_state(AFTER).apps
    assert (
        not new.get_model("wagtailcore", "GroupPagePermission")
        .objects.filter(
            permission__codename="change_page", page__content_type__model="eventindexpage"
        )
        .exists()
    )
    assert not new.get_model("auth", "Group").objects.filter(name=roles.PAGE_EDITORS).exists()
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())

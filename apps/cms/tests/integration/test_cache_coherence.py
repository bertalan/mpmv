"""ARC.40: the footer, help and snippet caches stay coherent across processes.

Each gunicorn worker and the task worker has its own LocMem cache. A process here is a LocMem
cache of its own (a separate `LOCATION`) with its generation memo expired: the change is made in
process B, and process A, which cached the old answer, must answer the new one.
"""

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from django.core.cache import cache
from django.test import Client, override_settings

from apps.cms import help as help_lookup
from apps.cms import snippet_cache
from apps.cms.tests.factories import (
    ContentSnippetFactory,
    FooterColumnFactory,
    FooterSettingsFactory,
    HelpEntryFactory,
)
from apps.core import cache_generations
from apps.core.i18n import primary_language
from tests.i18n import language_prefix

pytestmark = pytest.mark.django_db


@contextmanager
def process(name: str) -> Iterator[None]:
    cache_generations.forget()  # another process, or the same one after MEMO_SECONDS
    with override_settings(
        CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                "LOCATION": f"arc40-{name}",
            }
        }
    ):
        yield
    cache_generations.forget()


@pytest.fixture(autouse=True)
def _processes_start_empty() -> None:
    for name in ("a", "b"):
        with process(name):
            cache.clear()


def test_a_footer_edit_in_one_process_shows_in_another(client: Client) -> None:
    column = FooterColumnFactory.create(
        settings=FooterSettingsFactory.create(), language=primary_language(), title="Company"
    )
    url = language_prefix(primary_language()) + "/"
    with process("a"):
        assert "Company" in client.get(url).content.decode()
    with process("b"):
        column.title = "Firm"
        column.save()
    with process("a"):
        html = client.get(url).content.decode()
    assert "Firm" in html
    assert "Company" not in html


def test_a_help_edit_in_one_process_shows_in_another() -> None:
    entry = HelpEntryFactory.create(kind="route", key="home", title="First")
    with process("a"):
        found = help_lookup.help_for("home", "", primary_language())
        assert found is not None
        assert found.title == "First"
    with process("b"):
        entry.title = "Second"
        entry.save()
    with process("a"):
        found = help_lookup.help_for("home", "", primary_language())
    assert found is not None
    assert found.title == "Second"


def test_a_new_help_entry_in_one_process_shows_in_another() -> None:
    """The cached set of known keys is per generation too: a new route entry is found."""
    with process("a"):
        found = help_lookup.help_for("home", "", primary_language())
        assert found is None or found.source == "general"
    with process("b"):
        HelpEntryFactory.create(kind="route", key="home", title="Home help")
    with process("a"):
        found = help_lookup.help_for("home", "", primary_language())
    assert found is not None
    assert found.title == "Home help"


def test_a_snippet_unpublished_in_one_process_moves_the_key_in_another() -> None:
    snippet = ContentSnippetFactory.create()
    with process("a"):
        key = snippet_cache.fragment_key(7, primary_language())
    with process("b"):
        snippet.unpublish()
    with process("a"):
        assert snippet_cache.fragment_key(7, primary_language()) != key

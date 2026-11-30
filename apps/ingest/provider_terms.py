"""The legal text a vendor accepts before its own AI provider opens (ING.14, CMP.42).

`ingest` and `compliance` are independent apps, so the text lives in `compliance` and is handed
to `ingest` as plain values: the Manager (an adapter above both) registers them at start-up.
Nothing here holds the text itself, only its stable keys, its version and its languages.
"""

from dataclasses import dataclass

from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True)
class Terms:
    version: str  # one version for all languages; stored with each recorded act
    article_key: str  # act (a): the article with its annex
    liability_key: str  # act (b): the separate approval of the limitation of liability
    languages: tuple[str, ...]


_current: Terms | None = None


def register(terms: Terms) -> None:
    global _current
    _current = terms


def current() -> Terms:
    if _current is None:
        raise ImproperlyConfigured("The AI vendor terms are not registered (apps.manager).")
    return _current

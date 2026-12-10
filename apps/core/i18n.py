"""Language-prefix routing helpers (spec 09 §9.2, I18N.1).

`/` is the primary language (settings.LANGUAGE_CODE, the first of MPMV_LANGUAGES) with no
prefix; every other language in
settings.LANGUAGES gets `/<code>/`. Nothing here lists languages: adding one is a settings entry.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import wraps
from typing import Any, cast

from django.conf import settings
from django.http import HttpRequest
from django.urls import translate_url
from django.utils import translation

from mpmv.log_redaction import has_secret_path


def language_choices() -> list[tuple[str, str]]:
    """`choices` for language fields, read from settings when used (I18N.2).

    Fields pass this callable, not the list: migrations then reference it by name, so adding a
    language to settings.LANGUAGES needs no migration (`apps.core.fields.LanguageField`).
    """
    return [(str(code), str(name)) for code, name in settings.LANGUAGES]


def primary_language() -> str:
    """The primary language, read from settings when called.

    Model fields use this callable as `default`: a literal `settings.LANGUAGE_CODE` would be
    frozen at import and migrations would drift when MPMV_LANGUAGES changes.
    """
    return str(settings.LANGUAGE_CODE)


# Set on the request when a page shows the text of another language in place of a missing
# translation: the language actually shown. The layout reads it for the notice (I18N.21, I18N.22).
FALLBACK_ATTR = "language_fallback"


def configured_languages() -> list[str]:
    """Language codes in the configured order (primary first)."""
    return [code for code, _name in settings.LANGUAGES]


def translate_path(path: str, language: str) -> str:
    """The same page in another configured language; unchanged if the path is not translatable.

    Django's `translate_url` only resolves paths in the active language, so the path is resolved
    in its own language first (the prefix it carries, or the primary language when it has none).
    Query string and fragment are kept; routes outside `i18n_patterns` are returned as they are.
    """
    if language not in configured_languages():
        return path
    source = translation.get_language_from_path(path) or settings.LANGUAGE_CODE
    with translation.override(source):
        return translate_url(path, language)


@dataclass(frozen=True)
class LanguageLink:
    """One entry of the language switcher."""

    code: str
    name: str  # in its own language ("Italiano")
    url: str  # where the switch leads: the object in that language, else where it stays
    current: bool
    available: bool  # False: the object has no translation in this language
    # True: the switch itself flashes the "not yet available" notice, as `url` is a page in
    # another language (an event: no fallback). A served fallback shows its own notice.
    notice: bool = False
    # True: an anonymous visitor's switcher is a plain GET link to `url` (SEO.6 3/3: no form, so
    # no CSRF token and the page can be cached); False: the CSRF-protected POST to
    # `switch_language`, which also stores the preference.
    plain: bool = False


def hreflang_alternates(urls: Mapping[str, str]) -> list[tuple[str, str]]:
    """The `hreflang` set of an object from its `{language: URL}` of existing translations, in
    the configured order, with `x-default` on the source language's URL (spec 09, I18N.6).

    The language switcher reads the same mapping (`switcher_links`): its translation targets and
    the alternates cannot drift apart.
    """
    alternates = [(code, urls[code]) for code in configured_languages() if code in urls]
    source = settings.LANGUAGE_CODE
    alternates.extend(("x-default", url) for code, url in list(alternates) if code == source)
    return alternates


def switcher_links(
    urls: Mapping[str, str],
    current: str,
    home: Callable[[str], str],
    stay: Callable[[str], tuple[str, bool] | None] | None = None,
    *,
    plain: bool = False,
) -> list[LanguageLink]:
    """One switcher entry per configured language for an object with translations `urls`
    (`{language: URL}`, the mapping of `hreflang_alternates`): the translation where there is
    one. Otherwise `stay(language)` says where the visitor stays, as `(URL, flash)` (I18N.22): the
    same object under the new prefix, whose fallback page shows the notice itself, or an
    original-language page with `flash` set, for the switch to show it. Without `stay` (or when
    it returns None) the switch leads to `home(language)`, flagged for the notice."""
    links = []
    for code in configured_languages():
        url = urls.get(code)
        notice = False
        if url is None:
            target = stay(code) if stay is not None else None
            url, notice = target if target is not None else (home(code), True)
        links.append(
            LanguageLink(
                code=code,
                name=str(translation.get_language_info(code)["name_local"]),
                url=url,
                current=code == current,
                available=code in urls,
                notice=notice,
                plain=plain,
            )
        )
    return links


def language_switch_home[V: Callable[..., Any]](view: V) -> V:
    """Mark a view whose URL carries a secret (action link, application key, claim key): its
    language switcher leads to the other language's home and never writes the URL, with its
    token, into the page (crawlers, Referer). No notice: there is no object to translate."""

    @wraps(view)
    def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
        request.language_switch_home = True  # type: ignore[attr-defined]
        return view(request, *args, **kwargs)

    wrapper.language_switch_home = True  # type: ignore[attr-defined]  # marker for the URL guard
    return cast(V, wrapper)


def switch_goes_home(request: HttpRequest | None) -> bool:
    """Whether the language switch goes to the home page instead of the page's own path: the view
    is marked `language_switch_home`, or the full path, query string included, matches a secret
    path pattern of the logs (CORE.34; a 404 on a mistyped action link runs no view and would
    echo its token, and a relayed link can carry one in its query)."""
    if request is None:
        return False
    return bool(getattr(request, "language_switch_home", False)) or has_secret_path(
        request.get_full_path()
    )


def path_carries_secret(path: str) -> bool:
    """Whether `path` resolves to a view marked `language_switch_home`: its URL holds a secret, so
    it must not be copied anywhere (session, page, redirect target). The path is tried under every
    configured language, as `i18n_patterns` only match the active language's prefix: a German page
    seen by a request in Italian must be recognised too. A path matching a secret path pattern of
    the logs counts even when it resolves to nothing (CORE.34)."""
    from django.urls import Resolver404, resolve

    if has_secret_path(path):
        return True

    for code in configured_languages():
        with translation.override(code):
            try:
                match = resolve(path)
            except Resolver404:
                continue
        if getattr(match.func, "language_switch_home", False):
            return True
    return False

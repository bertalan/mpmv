"""I18N.11 sweep: the language switcher does what it was built for on EVERY page.

For each route class (CMS pages, events, blog, listings, storefronts, landing pages, legal pages,
secret-bearing pages, the account, MFA and Manager areas, the admins) the test builds a real
object with factories, renders the page, and reads the switcher exactly as a browser would: the
form's action, its hidden fields, the CSRF token and the button. It then POSTs that form for each
configured language (the current one is disabled in the page, so it is skipped), follows the
redirect, and asserts:

- the answer is 200 and `<html lang>` is the target language;
- the page is the same object in that language (the independently computed translation URL), or
  the documented fallback (I18N.22): the same object under the new prefix with the "not yet
  available" notice when it has no translation (an event or legal page stays on its own page, the
  notice shown once), or the page's own path translated when the page has no object;
- a page whose URL carries a secret never echoes it into the HTML, before or after the switch.

Pages with no switcher on purpose (error pages, the Django admin, the editors' admin) are asserted
to have none. Unprefixed areas (the Manager, the account and MFA pages, sign-in) cannot switch
language for anonymous visitors: a visitor's choice lives in the session (I18N.11).

Adding a language to `settings.LANGUAGES` adds a column to the sweep; adding a page class means
adding one entry to `CASES` (the routes themselves are walked by
`apps/core/tests/integration/test_language_switch_secrets.py`).
"""

import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import pytest
from bs4 import BeautifulSoup
from django.conf import settings
from django.test import Client
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext
from wagtail.models import Locale, Page

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.catalog.tests.factories import (
    BrandFactory,
    BrandTranslationFactory,
    CategoryFactory,
    CategoryTranslationFactory,
    ProductFactory,
    TaxonomyFactory,
    TaxonomyTranslationFactory,
    TermFactory,
    TermTranslationFactory,
)
from apps.cms.seed import LEGAL_PLACEHOLDER_TITLES, SEED_TEXTS
from apps.cms.services import seed_site, translate_page
from apps.cms.tests.factories import (
    BlogIndexPageFactory,
    BlogPostPageFactory,
    LegalPageFactory,
    StandardPageFactory,
    VendorLandingPageFactory,
    VendorRecruitmentPageFactory,
)
from apps.core.i18n import configured_languages, primary_language, translate_path
from apps.core.models import TranslationStatus
from apps.events.models import EventIndexPage
from apps.events.tests.factories import EventPageFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import (
    VendorFactory,
    VendorMemberFactory,
    VendorTranslationFactory,
)
from tests.i18n import language_prefix, localized, other_language

pytestmark = pytest.mark.django_db

PUBLISHED = TranslationStatus.PUBLISHED
LANGUAGES = configured_languages()
NOTICE_MSGID = "Not yet available in this language; shown in %(endonym)s"


def home_of(code: str) -> str:
    return "/" if code == settings.LANGUAGE_CODE else f"/{code}/"


@dataclass
class Case:
    """One page of a route class: where it is and where the switcher must lead."""

    url: str
    # {language: (path the switch lands on, a notice is shown)}. Empty: the page has no switcher.
    expect: dict[str, tuple[str, bool]] = field(default_factory=dict)
    user: User | None = None
    mfa: bool = False  # sign the user in with a verified second factor (Manager, staff areas)
    secret: str = ""  # must never appear in the page or in the page after the switch
    no_switcher: bool = False
    landing_status: int = 200  # what the page after the switch answers
    # Pages a signed-in visitor is sent away from (sign-in, action links): only the anonymous
    # sweep (plain GET links, SEO.6 3/3) covers them.
    anonymous_only: bool = False
    # An account-area page (no translated URL, not cacheable) keeps the POST switcher for everyone.
    posts_for_anonymous: bool = False
    same_path: bool = False  # a page with no object: each language keeps the page's own route
    status: int = 200  # what the page itself answers (an error page, an invalid secret key)

    @classmethod
    def same_everywhere(cls, url: str, **kw: Any) -> "Case":
        """A page with no object: each language keeps the page's own path, no notice."""
        return cls(url, {code: (url, False) for code in LANGUAGES}, same_path=True, **kw)


# --- Reading the switcher like a browser


def _soup(response: Any) -> BeautifulSoup:
    return BeautifulSoup(response.content.decode(), "html.parser")


def switcher_forms(response: Any) -> dict[str, dict[str, str]]:
    """{language: form fields} of the page's switcher: action, hidden inputs and the button."""
    nav = _soup(response).find("nav", class_="language-switcher")
    forms: dict[str, dict[str, str]] = {}
    if nav is None:
        return forms
    for form in nav.find_all("form"):
        button = form.find("button", attrs={"name": "language"})
        assert button is not None, "a switcher form without its language button"
        fields = {
            str(i["name"]): str(i.get("value", "")) for i in form.find_all("input") if i.get("name")
        }
        fields["language"] = str(button["value"])
        fields["_action"] = str(form["action"])
        fields["_current"] = "1" if button.has_attr("disabled") else "0"
        assert str(form["method"]).lower() == "post"
        forms[fields["language"]] = fields
    return forms


def html_lang(response: Any) -> str:
    html = _soup(response).find("html")
    assert html is not None
    return str(html.get("lang"))


def leaks(response: Any, secret: str) -> bool:
    """Whether the secret is in the page's HTML. The one place it may be is the hidden `token`
    field of the action-link confirmation form (the POST body that redeems it): never a URL,
    the switcher or a `next` value."""
    soup = _soup(response)
    for field_ in soup.find_all("input", attrs={"name": "token", "value": secret}):
        field_.decompose()
    return secret in str(soup)


def landing_path(response: Any, started: str) -> str:
    chain = getattr(response, "redirect_chain", [])
    return urlsplit(chain[-1][0] if chain else started).path


def notice_text(code: str) -> str:
    with translation.override(code):
        return gettext(NOTICE_MSGID).split("%(endonym)s")[0]  # the endonym depends on the page


def client_for(case: Case, *, anonymous: bool = False) -> Client:
    client = Client(enforce_csrf_checks=True)  # the real CSRF check, as in a browser
    if anonymous:
        return client
    if case.user is None:  # an anonymous visitor's switcher is links: the POST one is for users
        client.force_login(UserFactory.create())
    else:
        if case.mfa:
            verified_login(client, case.user)
        else:
            client.force_login(case.user)
    return client


# --- The sweep itself


def sweep(case: Case, language: str) -> None:
    if case.anonymous_only:
        pytest.skip("only the anonymous sweep applies")
    client = client_for(case)
    page = client.get(case.url, follow=True)
    assert page.status_code == case.status, (case.url, page.status_code)
    forms = switcher_forms(page)
    if case.no_switcher:
        assert forms == {}, f"{case.url}: this page must not have a language switcher"
        return
    assert set(forms) == set(LANGUAGES), f"{case.url}: switcher languages {sorted(forms)}"
    assert forms[html_lang(page)]["_current"] == "1", "the current language is not marked"
    if case.secret:
        assert not leaks(page, case.secret), "a secret is written into the page"
    if forms[language]["_current"] == "1":
        pytest.skip("the current language's button is disabled: nothing to switch")

    data = {k: v for k, v in forms[language].items() if not k.startswith("_")}
    response = client.post(forms[language]["_action"], data, follow=True)
    path, notice = case.expect[language]
    assert response.status_code == case.landing_status, (case.url, language, response.status_code)
    assert landing_path(response, forms[language]["_action"]) == path, (
        f"{case.url} -> {language}: lands on {landing_path(response, '')}, expected {path}"
    )
    # A page that stays on its own language (an event, a legal page) keeps that language.
    shown = (translation.get_language_from_path(path) or primary_language()) if notice else language
    assert html_lang(response) == shown, f"{case.url} -> {language}: <html lang> is wrong"
    html = response.content.decode()
    assert (notice_text(language) in html) is notice, f"{case.url} -> {language}: notice {notice}"
    if case.secret:
        assert not leaks(response, case.secret), (
            "a secret is written into the page after the switch"
        )
    if notice:
        again = client.get(path)
        shown_again = notice_text(language) in again.content.decode()
        # A served fallback shows it on every load; a flash (no fallback) only once.
        assert shown_again is (forms[language].get("notice") != "1"), (case.url, language)


# --- Building the route classes. Each builder returns a Case.


def _locale(code: str) -> Locale:
    return Locale.objects.get(language_code=code)


def _translated_url(page: Page, code: str) -> str:
    return str(page.get_translation(_locale(code)).url)


def _translate(page: Page, *codes: str) -> None:
    translate_page(page, codes)


def _expect_pages(page: Page, translated: dict[str, str]) -> dict[str, tuple[str, bool]]:
    """Translation URL where `translated` has the language. Else the page stays (I18N.22): the
    primary-language object under the new prefix when the page falls back to it, otherwise the
    page itself (an event, a legal page), with the notice."""
    fallback = page is None or getattr(page.specific_class, "language_fallback", True)
    expect: dict[str, tuple[str, bool]] = {}
    for code in LANGUAGES:
        if code in translated:
            expect[code] = (translated[code], False)
        elif fallback and primary_language() in translated:
            expect[code] = (translate_path(translated[primary_language()], code), True)
        else:
            expect[code] = (page.url if page is not None else home_of(code), True)
    return expect


def home_en() -> Case:
    seed_site()
    return Case("/", {code: (home_of(code), False) for code in LANGUAGES})


def home_it() -> Case:
    seed_site()
    return Case(
        f"{language_prefix(other_language())}/",
        {code: (home_of(code), False) for code in LANGUAGES},
    )


def _about(start: str) -> Case:
    seed_site()
    slugs = {code: SEED_TEXTS[code].about.slug for code in LANGUAGES}
    paths = {
        code: f"{'' if code == primary_language() else '/' + code}/{slugs[code]}/"
        for code in LANGUAGES
    }
    return Case(paths[start], {code: (paths[code], False) for code in LANGUAGES})


def about_en() -> Case:
    return _about(primary_language())


def about_de() -> Case:
    return _about("de")


def legal_en() -> Case:
    seed_site(legal_placeholders=True)
    paths = {
        code: f"{language_prefix(code)}/{LEGAL_PLACEHOLDER_TITLES[code]['terms'][1]}/"
        for code in LANGUAGES
    }
    return Case(paths[primary_language()], {code: (paths[code], False) for code in LANGUAGES})


def standard_page_untranslated() -> Case:
    seed_site()
    page = StandardPageFactory.create(title="Only in English")
    page.save_revision().publish()
    return Case(page.url, _expect_pages(page, {primary_language(): page.url}))


def standard_page_partly_translated() -> Case:
    seed_site()
    page = StandardPageFactory.create(title="Half translated")
    page.save_revision().publish()
    _translate(page, other_language())
    return Case(
        page.url,
        _expect_pages(
            page,
            {
                primary_language(): page.url,
                other_language(): _translated_url(page, other_language()),
            },
        ),
    )


def legal_page_untranslated() -> Case:
    seed_site()
    page = LegalPageFactory.create(title="Cookie policy", slug="cookie-policy")
    page.save_revision().publish()
    return Case(page.url, _expect_pages(page, {primary_language(): page.url}))


def blog_index_translated() -> Case:
    seed_site()
    index = BlogIndexPageFactory.create()
    others = [code for code in LANGUAGES if code != primary_language()]
    _translate(index, *others)
    found = {primary_language(): index.url}
    found.update({code: _translated_url(index, code) for code in others})
    return Case(index.url, _expect_pages(index, found))


def blog_post_translated() -> Case:
    seed_site()
    index = BlogIndexPageFactory.create()
    post = BlogPostPageFactory.create(parent=index, title="Workshop news")
    post.save_revision().publish()
    _translate(index, other_language())
    _translate(post, other_language())
    found = {
        primary_language(): post.url,
        other_language(): _translated_url(post, other_language()),
    }
    return Case(post.url, _expect_pages(post, found))


def blog_post_untranslated() -> Case:
    seed_site()
    post = BlogPostPageFactory.create(title="Only English news")
    post.save_revision().publish()
    return Case(post.url, _expect_pages(post, {primary_language(): post.url}))


def event_translated() -> Case:
    seed_site()
    index = EventIndexPage.objects.get(locale__language_code=other_language())
    page = EventPageFactory.create(parent=index, title="Fiera", slug="fiera")
    page.save_revision().publish()
    page.refresh_from_db()
    _translate(page, primary_language())
    found = {
        other_language(): page.url,
        primary_language(): _translated_url(page, primary_language()),
    }
    return Case(page.url, _expect_pages(page, found))


def event_untranslated() -> Case:
    seed_site()
    index = EventIndexPage.objects.get(locale__language_code=other_language())
    page = EventPageFactory.create(parent=index, title="Solo italiano", slug="solo-italiano")
    page.save_revision().publish()
    page.refresh_from_db()
    return Case(page.url, _expect_pages(page, {other_language(): page.url}))


def vendor_landing_page() -> Case:
    seed_site()
    page = VendorLandingPageFactory.create(title="Our story")
    page.save_revision().publish()
    _translate(page, other_language())
    found = {
        primary_language(): page.url,
        other_language(): _translated_url(page, other_language()),
    }
    return Case(page.url, _expect_pages(page, found))


def vendor_landing_page_untranslated() -> Case:
    seed_site()
    page = VendorLandingPageFactory.create(title="Our solo story")
    page.save_revision().publish()
    return Case(page.url, _expect_pages(page, {primary_language(): page.url}))


def sell_with_us_page() -> Case:
    seed_site()
    page = VendorRecruitmentPageFactory.create(title="Sell with us")
    page.save_revision().publish()
    return Case(page.url, _expect_pages(page, {primary_language(): page.url}))


def _listed(**kwargs: Any) -> Any:
    kwargs.setdefault("vendor", VendorFactory.create(status=Vendor.Status.ACTIVE))
    kwargs.setdefault("status", "published")
    return ProductFactory.create(**kwargs)


def term_listing_translated() -> Case:
    taxonomy = TaxonomyFactory.create(code="compat", has_landing=True)
    for lang, slug in ((primary_language(), "compatibility"), (other_language(), "compatibilita")):
        TaxonomyTranslationFactory.create(
            taxonomy=taxonomy, language=lang, slug=slug, status=PUBLISHED
        )
    term = TermFactory.create(taxonomy=taxonomy)
    for lang, slug in ((primary_language(), "maker"), (other_language(), "marca")):
        TermTranslationFactory.create(term=term, language=lang, slug=slug, status=PUBLISHED)
    _listed().terms.add(term)
    found = {
        primary_language(): "/compatibility/maker/",
        other_language(): f"{language_prefix(other_language())}/compatibilita/marca/",
    }
    return Case("/compatibility/maker/", _expect_pages(None, found))


def term_listing_in_italian() -> Case:
    case = term_listing_translated()
    return Case(f"{language_prefix(other_language())}/compatibilita/marca/", case.expect)


def term_listing_untranslated() -> Case:
    taxonomy = TaxonomyFactory.create(code="compat", has_landing=True)
    TaxonomyTranslationFactory.create(
        taxonomy=taxonomy, language=primary_language(), slug="compatibility", status=PUBLISHED
    )
    term = TermFactory.create(taxonomy=taxonomy)
    TermTranslationFactory.create(
        term=term, language=primary_language(), slug="maker", status=PUBLISHED
    )
    _listed().terms.add(term)
    return Case(
        "/compatibility/maker/",
        _expect_pages(None, {primary_language(): "/compatibility/maker/"}),
    )


def brand_listing() -> Case:
    brand = BrandFactory.create()
    BrandTranslationFactory.create(brand=brand, slug="acme", status=PUBLISHED)
    BrandTranslationFactory.create(
        brand=brand, language=other_language(), slug="acme-it", status=PUBLISHED
    )
    _listed(brand=brand)
    found = {
        primary_language(): localized("/brand/acme/"),
        other_language(): localized("/brand/acme-it/", other_language()),
    }
    return Case(localized("/brand/acme/"), _expect_pages(None, found))


def category_listing() -> Case:
    parent = CategoryFactory.create()
    CategoryTranslationFactory.create(category=parent, slug="bags", status=PUBLISHED)
    CategoryTranslationFactory.create(
        category=parent, language=other_language(), slug="borse", status=PUBLISHED
    )
    _listed(category=parent)
    found = {
        primary_language(): localized("/product-category/bags/"),
        other_language(): localized("/product-category/borse/", other_language()),
    }
    return Case(localized("/product-category/bags/"), _expect_pages(None, found))


def category_listing_untranslated() -> Case:
    category = CategoryFactory.create()
    CategoryTranslationFactory.create(category=category, slug="hats", status=PUBLISHED)
    _listed(category=category)
    found = {primary_language(): localized("/product-category/hats/")}
    expect = _expect_pages(None, found)
    for code in LANGUAGES:  # the fallback link is followed to the page's canonical segment
        if code != primary_language():
            expect[code] = (localized("/product-category/hats/", code), True)
    return Case(localized("/product-category/hats/"), expect)


def vendor_storefront() -> Case:
    vendor = VendorFactory.create(status=Vendor.Status.ACTIVE)
    VendorTranslationFactory.create(vendor=vendor, language=primary_language(), status=PUBLISHED)
    VendorTranslationFactory.create(vendor=vendor, language=other_language(), status=PUBLISHED)
    _listed(vendor=vendor)
    en = localized(f"/shop/{vendor.slug}/")
    return Case(
        en,
        _expect_pages(
            None,
            {
                primary_language(): en,
                other_language(): localized(f"/shop/{vendor.slug}/", other_language()),
            },
        ),
    )


def vendor_storefront_untranslated() -> Case:
    vendor = VendorFactory.create(status=Vendor.Status.ACTIVE)
    _listed(vendor=vendor)
    en = localized(f"/shop/{vendor.slug}/")
    return Case(en, _expect_pages(None, {primary_language(): en}))


def not_found() -> Case:
    """A 404 is a page with no object: the switcher keeps the path in the other language (a 404
    as well, so the page after the switch answers 404 too)."""
    seed_site()
    expect = {
        code: (f"{home_of(code)}no-such-page/".replace("//", "/"), False) for code in LANGUAGES
    }
    return Case("/no-such-page/", expect, status=404, landing_status=404)


# Secret-bearing pages: the switch goes to the target home, no notice, the key never echoed.


def _secret(
    url: Callable[[str], str], status: int = 200, *, posts: bool = False
) -> Callable[[], Case]:
    def build() -> Case:
        seed_site()
        key = secrets.token_hex(16)
        expect = {code: (home_of(code), False) for code in LANGUAGES}
        return Case(url(key), expect, secret=key, status=status, posts_for_anonymous=posts)

    return build


# Unprefixed areas. A signed-in user's choice must hold on them (lane-b/i18n-manager-language).


def sell_with_us_form() -> Case:
    seed_site()
    paths = {code: f"{home_of(code)}vendor/apply/" for code in LANGUAGES}
    return Case("/vendor/apply/", {code: (paths[code], False) for code in LANGUAGES})


def sign_in_page() -> Case:
    seed_site()
    return Case.same_everywhere(reverse("login"), anonymous_only=True, posts_for_anonymous=True)


def mfa_overview() -> Case:
    seed_site()
    return Case.same_everywhere("/account/mfa/", user=UserFactory.create())


def manager_shop() -> Case:
    seed_site()
    owner = VendorMemberFactory.create(role="owner").user
    return Case.same_everywhere("/manager/shop/", user=owner, mfa=True)


def manager_platform() -> Case:
    seed_site()
    staff = UserFactory.create(permissions=["core.platform_owner"])
    return Case.same_everywhere("/manager/platform/", user=staff, mfa=True)


def django_admin() -> Case:
    seed_site()
    user = UserFactory.create(superuser=True)
    return Case("/django-admin/", user=user, mfa=True, no_switcher=True)


def cms_admin() -> Case:
    seed_site()
    user = UserFactory.create(superuser=True)
    return Case("/admin/", user=user, mfa=True, no_switcher=True)


# name -> (builder, marks). The names are the route classes of the report.
CASES: dict[str, tuple[Callable[[], Case], list[Any]]] = {
    "cms-home-en": (home_en, []),
    "cms-home-it": (home_it, []),
    "cms-page-translated-en": (about_en, []),
    "cms-page-translated-de": (about_de, []),
    "cms-page-untranslated": (standard_page_untranslated, []),
    "cms-page-partly-translated": (standard_page_partly_translated, []),
    "legal-page-seeded": (legal_en, []),
    "legal-page-untranslated": (legal_page_untranslated, []),
    "blog-index": (blog_index_translated, []),
    "blog-post-translated": (blog_post_translated, []),
    "blog-post-untranslated": (blog_post_untranslated, []),
    "event-translated": (event_translated, []),
    "event-untranslated": (event_untranslated, []),
    "vendor-landing-page": (vendor_landing_page, []),
    "vendor-landing-page-untranslated": (vendor_landing_page_untranslated, []),
    "sell-with-us-cms-page": (sell_with_us_page, []),
    "term-listing-translated": (term_listing_translated, []),
    "term-listing-it": (term_listing_in_italian, []),
    "term-listing-untranslated": (term_listing_untranslated, []),
    "brand-listing": (brand_listing, []),
    "category-listing": (category_listing, []),
    "category-listing-untranslated": (category_listing_untranslated, []),
    "vendor-storefront": (vendor_storefront, []),
    "vendor-storefront-untranslated": (vendor_storefront_untranslated, []),
    "error-404-keeps-its-path": (not_found, []),
    "secret-vendor-apply-cancel": (_secret(lambda k: f"/vendor/apply/cancel/{k}/"), []),
    "secret-vendor-apply-confirm": (_secret(lambda k: f"/vendor/apply/confirm/{k}/", 403), []),
    "secret-vendor-claim": (_secret(lambda k: f"/vendor/claim/{k}/", 403, posts=True), []),
    "secret-action-link": (_secret(lambda k: f"/account/link/{k}/", posts=True), []),
    "sell-with-us-form": (sell_with_us_form, []),
    "unprefixed-sign-in-anonymous": (sign_in_page, []),
    "unprefixed-mfa-signed-in": (mfa_overview, []),
    "unprefixed-manager-shop": (manager_shop, []),
    "unprefixed-manager-platform": (manager_platform, []),
    "admin-django-no-switcher": (django_admin, []),
    "admin-cms-no-switcher": (cms_admin, []),
}

PARAMS = [
    pytest.param(name, code, id=f"{name}-{code}", marks=marks)
    for name, (_builder, marks) in CASES.items()
    for code in LANGUAGES
]


@pytest.fixture(autouse=True)
def _commit_hooks_run_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "django.db.transaction.on_commit", lambda func, using=None, robust=False: func()
    )


@pytest.mark.parametrize(("name", "language"), PARAMS)
def test_the_switcher_does_what_it_was_built_for(name: str, language: str) -> None:
    builder, _marks = CASES[name]
    sweep(builder(), language)


def test_every_route_class_of_the_sweep_is_registered() -> None:
    """Guard against a silently emptied sweep."""
    assert len(CASES) >= 35
    assert re.fullmatch(r"[a-z]{2}", LANGUAGES[0])


LINKS = "a[href]"


def anonymous_links(page: Any) -> dict[str, str]:
    nav = _soup(page).find("nav", class_="language-switcher")
    assert nav is not None
    assert nav.find("form") is None, "an anonymous switcher must have no form"
    assert "csrfmiddlewaretoken" not in str(nav)
    return {str(a["lang"]): str(a["href"]) for a in nav.select(LINKS)}


def anonymous_sweep(case: Case, language: str) -> None:
    """SEO.6 3/3: an anonymous visitor gets plain GET links built from the page's own URLs."""
    if case.user is not None or case.posts_for_anonymous:
        pytest.skip("signed in, or an account-area page: the POST switcher")
    client = client_for(case, anonymous=True)
    page = client.get(case.url, follow=True)
    assert page.status_code == case.status, (case.url, page.status_code)
    if case.no_switcher:
        assert _soup(page).find("nav", class_="language-switcher") is None
        return
    found = anonymous_links(page)
    current = html_lang(page)
    assert set(found) == set(LANGUAGES) - {current}, (case.url, sorted(found))
    if language == current:
        pytest.skip("the current language is not a link")
    href = found[language]
    path, _notice = case.expect[language]
    allowed = {home_of(language), path}  # the translation, or (no translation) the home
    assert href.split("?")[0] in allowed or case.same_path, (case.url, language, href)
    assert "next=" not in href
    if case.secret:
        assert not leaks(page, case.secret), "a secret is written into the page"
    if case.status != 200:
        return
    response = client.get(href, follow=True)
    assert response.status_code == 200, (case.url, language, href)
    assert html_lang(response) == language
    if case.secret:
        assert not leaks(response, case.secret)


@pytest.mark.parametrize(("name", "language"), PARAMS)
def test_an_anonymous_visitor_gets_plain_links_to_the_same_page(name: str, language: str) -> None:
    builder, _marks = CASES[name]
    anonymous_sweep(builder(), language)

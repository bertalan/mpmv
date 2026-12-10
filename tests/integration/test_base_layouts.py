"""THM.3 done-when: home, standard page and login render with `base` (spec 14 §14.3, §14.6).

The CMS.1 home and standard page templates and the sign-in (MFA verification) page now extend
the `base` theme's layouts: the built `theme.css` is linked, the skip link is the first focusable
element, the header carries the disclosure navigation, the language switcher and the help link,
and the help link sits in the same place in the header and the footer on every page.
"""

import json
import re

import pytest
from django.test import Client
from django.urls import reverse
from pytest_django.fixtures import Settings as SettingsWrapper

from apps.accounts.tests.factories import TOTPDeviceFactory, UserFactory
from apps.accounts.tests.mfa import password_login
from apps.cms.models import StandardPage
from apps.cms.services import seed_site
from apps.core.i18n import primary_language
from tests.i18n import other_language, translated

pytestmark = pytest.mark.django_db

HELP_URL = "/help/"
FOCUSABLE = re.compile(r"<(a|button|input|select|textarea)\b[^>]*>")


@pytest.fixture(autouse=True)
def site(settings: SettingsWrapper) -> None:
    settings.MPMV_HELP_URL = HELP_URL
    settings.MPMV_THEME_DEFAULT = "base"
    seed_site()


def render(client: Client, path: str) -> tuple[str, list[str]]:
    response = client.get(path)
    assert response.status_code == 200
    policy = response["Content-Security-Policy"]
    assert "'unsafe-inline'" not in policy
    assert "'unsafe-eval'" not in policy
    return response.content.decode(), [t.name for t in response.templates if t.name]


def login_page(client: Client) -> tuple[str, list[str]]:
    user = UserFactory.create(staff=True)
    TOTPDeviceFactory.create(user=user)
    password_login(client, user)
    return render(client, reverse("mfa:verify"))


@pytest.fixture(params=["home", "standard", "login"])
def rendered_page(request: pytest.FixtureRequest, client: Client) -> tuple[str, list[str]]:
    if request.param == "login":
        return login_page(client)
    if request.param == "standard":
        # The seeded page's slug is localised: "/about/" only exists when English is primary.
        about = StandardPage.objects.get(locale__language_code=primary_language(), depth=3)
        return render(client, about.url)
    return render(client, "/")


def body(html: str) -> str:
    return html.split("<body", 1)[1]


def test_the_page_extends_the_base_layout(rendered_page: tuple[str, list[str]]) -> None:
    html, templates = rendered_page
    assert "layouts/base.html" in templates
    assert "cms/base.html" not in templates
    assert "core/base.html" not in templates
    assert 'data-theme="base"' in html


def test_cms_pages_use_the_public_layout_and_login_the_account_layout(client: Client) -> None:
    assert "layouts/account.html" not in render(client, "/")[1]
    assert "layouts/account.html" in login_page(client)[1]


def test_the_built_theme_css_is_linked(rendered_page: tuple[str, list[str]]) -> None:
    html, _ = rendered_page
    assert re.search(r'<link rel="stylesheet" href="/static/themes/base/theme\.css"', html)
    assert "cms/site.css" not in html


def test_the_skip_link_is_the_first_focusable_element(rendered_page: tuple[str, list[str]]) -> None:
    html, _ = rendered_page
    first = FOCUSABLE.search(body(html))
    assert first is not None
    assert 'class="skip-link"' in first.group(0)
    assert 'href="#main"' in first.group(0)
    assert len(re.findall(r"<main\b", html)) == 1
    assert re.search(r'<main id="main"[^>]*tabindex="-1"', html)


def test_one_h1_per_page(rendered_page: tuple[str, list[str]]) -> None:
    html, _ = rendered_page
    assert len(re.findall(r"<h1\b", html)) == 1


def test_the_header_has_a_labelled_disclosure_navigation(
    rendered_page: tuple[str, list[str]],
) -> None:
    html, _ = rendered_page
    header = html.split('<header class="site-header">', 1)[1].split("</header>", 1)[0]
    nav = re.search(rf'<nav id="site-nav"[^>]*aria-label="{translated("Main")}"', header)
    assert nav is not None
    button = re.search(r"<button[^>]*aria-controls=\"site-nav\"[^>]*>", header)
    assert button is not None
    # Without JavaScript the list is simply shown and the menu button stays hidden.
    assert 'aria-expanded="false"' in button.group(0)
    assert " hidden" in button.group(0)
    assert 'x-data="disclosure"' in header


def test_the_header_has_the_language_switcher(rendered_page: tuple[str, list[str]]) -> None:
    html, _ = rendered_page
    header = html.split('<header class="site-header">', 1)[1].split("</header>", 1)[0]
    label = translated("Language")
    assert re.search(rf'<nav class="language-switcher" aria-label="{label}"', header)
    for code in (primary_language(), other_language()):
        assert f'lang="{code}"' in header  # a link, or a form button for a signed-in user


def test_the_help_link_sits_in_the_header_and_the_footer(
    rendered_page: tuple[str, list[str]],
) -> None:
    html, _ = rendered_page
    header = html.split('<header class="site-header">', 1)[1].split("</header>", 1)[0]
    footer = html.split('<footer class="site-footer">', 1)[1].split("</footer>", 1)[0]
    for part in (header, footer):
        assert re.search(rf'<a class="help-link" href="{HELP_URL}">', part)


def test_without_a_help_url_the_help_link_opens_the_customer_help(
    client: Client, settings: SettingsWrapper
) -> None:
    settings.MPMV_HELP_URL = ""
    html, _ = render(client, "/")
    assert '<a class="help-link" href="/help-centre/">' in html


def test_htmx_is_configured_for_the_strict_csp(rendered_page: tuple[str, list[str]]) -> None:
    html, _ = rendered_page
    meta = re.search(r"<meta name=\"htmx-config\" content='([^']*)'>", html)
    assert meta is not None
    config = json.loads(meta.group(1))
    assert config["allowEval"] is False
    assert config["allowScriptTags"] is False
    assert config["includeIndicatorStyles"] is False
    assert config["selfRequestsOnly"] is True


def test_only_same_origin_script_files_are_loaded(rendered_page: tuple[str, list[str]]) -> None:
    html, _ = rendered_page
    scripts = re.findall(r"<script\b([^>]*)>", html)
    # The one JSON-LD data block (SEO.7) is not executable; every other script loads a file.
    executable = [
        attrs
        for attrs in scripts
        if not re.search(r'(?:^|\s)type="application/ld\+json"(?:\s|$)', attrs)
    ]
    sources = [re.search(r'src="([^"]+)"', attrs) for attrs in executable]
    assert all(source is not None for source in sources), "inline <script> found"
    urls = [source.group(1) for source in sources if source is not None]
    assert all(url.startswith("/static/") for url in urls), urls
    assert "/static/vendor/htmx.min.js" in urls
    assert "/static/vendor/alpine-csp.min.js" in urls
    assert "/static/themes/base/js/base.js" in urls
    # The theme module registers its Alpine components before Alpine starts.
    assert urls.index("/static/themes/base/js/base.js") < urls.index(
        "/static/vendor/alpine-csp.min.js"
    )
    assert "<style" not in html
    assert not re.search(r"\sstyle=", html)


def test_the_login_switcher_returns_to_the_same_page(client: Client) -> None:
    html, _ = login_page(client)
    assert f'name="next" value="{reverse("mfa:verify")}"' in html


def test_only_the_base_layout_emits_a_json_ld_script() -> None:
    """The one graph per page comes from `{% page_graph_jsonld %}` in the base layout (SEO.7):
    no other template or tag may write an `application/ld+json` element."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    allowed = {"themes/base/templates/layouts/base.html"}
    offenders = [
        str(path.relative_to(root))
        for path in [*root.glob("apps/**/*.html"), *root.glob("themes/**/*.html")]
        if "application/ld+json" in path.read_text() and str(path.relative_to(root)) not in allowed
    ]
    assert offenders == []

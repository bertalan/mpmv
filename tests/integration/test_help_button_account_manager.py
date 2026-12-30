"""ARC.32 (part 2) sweep: the help button is on EVERY signed-in account and Manager page.

Part 1 put it on the storefront. This part covers the two unprefixed areas with their own chrome:

- the account area (the layout `layouts/account.html`: sign-in steps, second factor pages), which
  shares the storefront header, and
- the Manager shell (`manager/layout.html`, CORE.17), which has its own header.

For each page the signed-in user of the right role sees a real `<button>` named "Help for this
page" in the header's tools, immediately left of the user menu (whose "Help" item opens the same
dialog), with the page's route name, the static script and the dialog; nothing inline. An anonymous
visitor gets the login redirect as before and no help markup. Manager route names key help entries
(`manager:shop:profile`), and every Manager route name is a valid key.
"""

import re

import pytest
from bs4 import BeautifulSoup
from django.test import Client
from django.urls import resolve, reverse
from django.utils import translation
from django.utils.translation import gettext

from apps.accounts.tests.factories import UserFactory
from apps.accounts.tests.mfa import verified_login
from apps.catalog.tests.factories import ProductFactory
from apps.cms import engine
from apps.cms.tests.factories import HelpEntryFactory
from apps.compliance.tests.factories import NoticeFactory, TerminationNoticeFactory
from apps.core.tests.factories import PlatformOperatorFactory
from apps.events.tests.factories import EventPageFactory, primary_index
from apps.fitment.tests.factories import FitmentNodeFactory
from apps.ingest.tests.factories import SupplierSourceFactory
from apps.manager.checks import manager_routes
from apps.orders.tests.factories import (
    StaffDraftFactory,
    StaffDraftLineFactory,
    paid_vendor_order,
)
from apps.tax.tests.factories import TaxRegimeChangeRequestFactory
from apps.trust.tests.factories import TrustRulesFactory
from apps.vendors.tests.factories import (
    VendorClosureFactory,
    VendorFactory,
    VendorMemberFactory,
)
from tests.help_routes import NOT_PAGES

pytestmark = pytest.mark.django_db

ACCOUNT_ROUTES = ("mfa:overview", "mfa:setup", "mfa:totp")


def _soup(content: bytes) -> BeautifulSoup:
    return BeautifulSoup(content.decode(), "html.parser")


def _assert_help_chrome(response, expected_route: str) -> None:  # type: ignore[no-untyped-def]
    assert response.status_code == 200, response.request["PATH_INFO"]
    soup = _soup(response.content)
    assert soup.html is not None
    lang = str(soup.html["lang"])
    path = response.request["PATH_INFO"]

    tools = soup.select_one("header .user-tools")
    assert tools is not None, f"{path}: no help chrome in the header"
    button = tools.select_one("button.help-button")
    assert button is not None
    with translation.override(lang):
        assert button["aria-label"] == gettext("Help for this page")
    assert button["type"] == "button"
    assert button.has_attr("data-help-open")
    sibling = button.find_next_sibling()
    assert sibling is not None
    assert "user-menu" in sibling["class"], f"{path}: the button is not left of the user menu"
    assert tools.find_parent(class_="site-header__tools") is not None
    item = sibling.select_one("[data-help-open]")
    assert item is not None
    with translation.override(lang):
        assert item.get_text(strip=True) == gettext("Help")
    assert tools["data-help-url"] == "/_help/entry/"
    assert tools["data-help-lang"] == lang
    assert tools["data-help-route"] == expected_route
    assert soup.select_one("dialog#help-dialog") is not None
    scripts = [str(s.get("src", "")) for s in soup.find_all("script")]
    assert any(src.endswith("themes/base/js/help.js") for src in scripts)
    inline = [s for s in soup.find_all("script") if not s.get("src")]
    data_types = ("application/ld+json", "application/json")  # data (`json_script`), not code
    assert all(s.get("type") in data_types for s in inline)
    assert not [t for t in soup.find_all(True) if t.get("style")]


# --- The account area


@pytest.mark.parametrize("name", ACCOUNT_ROUTES)
def test_a_signed_in_user_has_the_help_button_on_the_account_page(name: str) -> None:
    client = Client()
    client.force_login(UserFactory.create())
    response = client.get(reverse(name), follow=True)
    _assert_help_chrome(response, expected_route=name)


@pytest.mark.parametrize("name", ACCOUNT_ROUTES)
def test_an_anonymous_visitor_is_sent_to_sign_in_with_no_help_markup(name: str) -> None:
    client = Client()
    response = client.get(reverse(name))
    assert response.status_code == 302  # to the sign-in page, as before this part
    assert "login" in response["Location"]
    assert not response.content  # a redirect carries no page, so no help markup


def test_the_account_page_lists_its_fields_from_the_form_markup() -> None:
    """The dialog's "Fields on this page" reads a paragraph's `label[for]` on the hand-written
    second factor forms (`help.js`): the page has one, and its control exists."""
    client = Client()
    client.force_login(UserFactory.create())
    soup = _soup(client.get(reverse("mfa:totp"), follow=True).content)
    labels = soup.select("main form p > label[for]")
    assert labels
    assert all(soup.find(id=str(label["for"])) is not None for label in labels)


# --- The Manager


def _shop_owner() -> tuple[object, object]:
    member = VendorMemberFactory.create(role="owner")
    return member.user, member.vendor


def _manager_pages() -> dict[str, str]:
    """{route name: signed-in role} of every page of the shell the sweep opens."""
    return {
        "manager:shop:dashboard": "shop",
        "manager:shop:profile": "shop",
        "manager:shop:orders": "shop",
        "manager:shop:order": "shop",
        "manager:shop:payments": "shop",
        "manager:shop:money": "shop",  # VEN.9
        "manager:shop:money_transactions": "shop",
        "manager:shop:money_payouts": "shop",
        "manager:shop:money_statement": "shop",
        "manager:platform:dashboard": "platform",
        "manager:platform:map": "platform",
        "manager:platform:notices": "platform",
        "manager:platform:notice": "platform",
        "manager:platform:profile_changes": "platform",
        "manager:platform:staff_roles": "platform",
        "manager:platform:user_sessions": "platform",
        "manager:platform:sessions_panic": "platform",
        "manager:platform:terminations": "platform",
        "manager:platform:termination": "platform",
        "manager:platform:fitment_scheme": "platform",  # FIT.1 part 2
        "manager:platform:fitment_categories": "platform",
        "manager:platform:fitment_nodes": "platform",
        "manager:platform:fitment_proposals": "platform",
        "manager:platform:fitment_node_new": "platform",
        "manager:platform:fitment_node": "platform",
        "manager:platform:fitment_node_merge": "platform",
        "manager:platform:catalog_products": "platform",  # CAT.11
        "manager:platform:catalog_product": "platform",
        "manager:platform:translation_queue": "platform",  # I18N.4
        "manager:shop:termination": "shop",
        "manager:shop:statements": "shop",
        "manager:shop:sales_terms": "shop",
        "manager:shop:shop_slug": "shop",  # VEN.37
        "manager:shop:return_policy": "shop",
        "manager:shop:ai_provider": "shop",
        "manager:shop:closures": "shop",  # VEN.20
        "manager:shop:closure_edit": "shop",
        "manager:shop:closure_remove": "shop",
        "manager:shop:tax_regime": "shop",  # VEN.11
        "manager:shop:tax_regime_withdraw": "shop",
        "manager:shop:events": "shop",  # EVT.4
        "manager:shop:event_new": "shop",
        "manager:shop:event_edit": "shop",
        "manager:shop:event_cancel": "shop",  # the confirmation page
        "manager:shop:event_translate": "shop",  # EVT.8
        "manager:shop:event_block_add": "shop",  # EVT.4 part 2
        "manager:shop:event_images": "shop",
        "manager:shop:order_amend": "shop",  # ORD.20 part 3
        "manager:shop:fitment": "shop",  # FIT.3
        "manager:shop:fitment_product": "shop",
        "manager:shop:fitment_proposals": "shop",
        "manager:shop:fitment_report": "shop",
        "manager:shop:fitment_import": "shop",  # FIT.4
        "manager:platform:orders": "platform",
        "manager:platform:order": "platform",
        "manager:platform:order_drafts": "platform",  # ORD.32
        "manager:platform:stray_payments": "platform",  # PAY.4
        "manager:platform:swiss_counter": "platform",  # CMP.15
        "manager:platform:supply_records": "platform",  # CMP.12 2/2
        "manager:platform:ingest_sources": "platform",  # ING.13
        "manager:platform:ingest_source": "platform",
        "manager:platform:ingest_source_new": "platform",
        "manager:platform:ingest_source_mapping": "platform",
        "manager:platform:shop_closures": "platform",  # VEN.20
        "manager:platform:shop_closures_vendor": "platform",
        "manager:platform:shop_closure_edit": "platform",
        "manager:platform:shop_closure_remove": "platform",
        "manager:platform:order_draft": "platform",
        "manager:platform:amendment_settings": "platform",
        "manager:platform:trust_rules": "platform",  # TRU.1 part 2
        "manager:platform:trust_rule": "platform",
        "manager:platform:trust_rule_new": "platform",
        "manager:platform:config": "platform",  # ARC.24
        "manager:platform:config_identity": "platform",
        "manager:platform:config_regions": "platform",  # ARC.24 part 4
    }


def _open(name: str) -> tuple[Client, str]:
    if _manager_pages()[name] == "shop":
        user, vendor = _shop_owner()
        kwargs = {}
        if name in ("manager:shop:order", "manager:shop:order_amend"):
            kwargs = {"public_id": paid_vendor_order(vendor).public_id}  # type: ignore[arg-type]
        if name == "manager:shop:fitment_product":
            kwargs = {"public_id": ProductFactory.create(vendor=vendor).public_id}
        if name in ("manager:shop:closure_edit", "manager:shop:closure_remove"):
            kwargs = {"public_id": VendorClosureFactory.create(vendor=vendor).public_id}
        if name == "manager:shop:tax_regime_withdraw":
            kwargs = {"public_id": TaxRegimeChangeRequestFactory.create(vendor=vendor).public_id}
        if name in (
            "manager:shop:event_edit",
            "manager:shop:event_cancel",
            "manager:shop:event_translate",
            "manager:shop:event_block_add",
        ):
            primary_index()
            event = EventPageFactory.create(vendor=vendor)
            event.save_revision().publish()  # a published event can be cancelled
            kwargs = {"public_id": event.public_id}
    else:
        user = UserFactory.create(
            permissions=[
                "core.platform_owner",
                "compliance.review_notices",
                "vendors.revert_storefront_profile",
                "vendors.view_all_vendors",
            ]
        )
        kwargs = {}
        if name == "manager:platform:notice":
            kwargs = {"public_id": NoticeFactory.create().public_id}
        if name == "manager:platform:termination":
            kwargs = {"public_id": TerminationNoticeFactory.create().public_id}
        if name in ("manager:platform:fitment_node", "manager:platform:fitment_node_merge"):
            kwargs = {"public_id": FitmentNodeFactory.create().public_id}
        if name == "manager:platform:catalog_product":
            kwargs = {"public_id": ProductFactory.create().public_id}
        if name == "manager:platform:config_identity":  # the configuration role edits it
            user = UserFactory.create(platform_role="config")
            PlatformOperatorFactory.create(open_ended=True)
        if name == "manager:platform:trust_rule":
            kwargs = {"version": TrustRulesFactory.create().version}  # type: ignore[dict-item]
        if name == "manager:platform:order":
            kwargs = {"public_id": paid_vendor_order().public_id}
        if name in ("manager:platform:ingest_source", "manager:platform:ingest_source_mapping"):
            kwargs = {"public_id": SupplierSourceFactory.create().public_id}
        if name.startswith("manager:platform:shop_closure"):
            closure = VendorClosureFactory.create()
            kwargs = {"vendor_id": closure.vendor.public_id}
            if name != "manager:platform:shop_closures_vendor":
                kwargs["public_id"] = closure.public_id
        if name == "manager:platform:shop_closures":
            kwargs = {}
        if name == "manager:platform:order_draft":
            draft = StaffDraftFactory.create()
            StaffDraftLineFactory.create(draft=draft)
            kwargs = {"public_id": draft.public_id}
    client = Client()
    verified_login(client, user)  # type: ignore[arg-type]
    return client, reverse(name, kwargs=kwargs)


@pytest.mark.parametrize("name", list(_manager_pages()))
def test_a_member_with_the_right_role_has_the_help_button_on_the_manager_page(name: str) -> None:
    client, url = _open(name)
    response = client.get(url)
    _assert_help_chrome(response, expected_route=name)
    soup = _soup(response.content)
    assert soup.select_one("header .manager-header__user") is not None  # the shell's own header
    assert soup.select_one("header.manager-header .user-tools") is not None
    assert soup.select_one("button.help-button") is not None


@pytest.mark.parametrize("name", list(_manager_pages()))
def test_an_anonymous_visitor_gets_the_login_redirect_on_the_manager_page(name: str) -> None:
    _client, url = _open(name)
    response = Client().get(url)
    assert response.status_code == 302
    assert "/account/login/" in response["Location"]


def _manager_route_names() -> set[str]:
    """The full URL name (`manager:shop:profile`) of every route under `/manager/`."""
    nil = "00000000-0000-0000-0000-000000000000"
    names = set()
    for route, space in manager_routes():
        assert space is not None
        path = "/" + re.sub(r"<[^>]+>", "0", re.sub(r"<uuid:[^>]+>", nil, route))
        assert resolve(path).view_name != "wagtail_serve", f"{route} fell through to Wagtail"
        names.add(resolve(path).view_name)
    return names


def test_the_sweep_opens_every_manager_page_route() -> None:
    uncovered = _manager_route_names() - set(_manager_pages()) - {"manager:shop:vendor"}
    uncovered -= set(NOT_PAGES)
    assert not uncovered, f"Manager routes the help sweep does not open: {sorted(uncovered)}"


def test_the_event_preview_has_the_help_button_keyed_by_its_manager_route() -> None:
    """The preview is the storefront page as visitors see it (not the Manager layout), but the
    help button asks for the Manager route's entry."""
    user, vendor = _shop_owner()
    primary_index()
    event = EventPageFactory.create(vendor=vendor)
    event.save_revision()
    client = Client()
    verified_login(client, user)  # type: ignore[arg-type]
    response = client.get(reverse("manager:shop:event_preview", args=[event.public_id]))
    assert response.status_code == 200
    tools = _soup(response.content).select_one("header .user-tools")
    assert tools is not None
    assert tools["data-help-route"] == "manager:shop:event_preview"


def test_the_vendor_picker_has_the_help_button_for_a_member_of_two_vendors() -> None:
    member = VendorMemberFactory.create(role="owner")
    VendorMemberFactory.create(user=member.user, vendor=VendorFactory.create(), role="staff")
    client = Client()
    verified_login(client, member.user)
    response = client.get(reverse("manager:shop:vendor"))
    _assert_help_chrome(response, expected_route="manager:shop:vendor")


def test_every_manager_route_name_can_key_a_help_entry() -> None:
    for name in _manager_route_names():
        assert engine.help_key_valid(name), name
        assert engine.help_route_name(name) == name


def test_a_help_entry_keyed_by_a_manager_route_answers_the_dialog() -> None:
    HelpEntryFactory.create(
        kind="route",
        key="manager:shop:profile",
        title="Your storefront",
        body="<p>Edit how shoppers see your shop.</p>",
    )
    client, _url = _open("manager:shop:profile")
    response = client.get("/_help/entry/", {"route": "manager:shop:profile", "lang": "en"})
    assert response.status_code == 200
    html = response.content.decode()
    assert "Your storefront" in html
    assert "Edit how shoppers see your shop." in html


def test_the_manager_form_markup_matches_what_the_dialog_lists() -> None:
    """ "Fields on this page" reads `main form .field > label`: the profile form has them, each
    with its help text in `.helptext` where the field has one."""
    client, url = _open("manager:shop:profile")
    soup = _soup(client.get(url).content)
    labels = soup.select("main form .field > label, main form .field__check > label")
    assert len(labels) >= 3
    assert soup.select("main form .field .helptext")


def test_the_manager_header_is_not_floating_and_is_script_free() -> None:
    client, url = _open("manager:shop:dashboard")
    html = client.get(url).content.decode()
    assert 'style="' not in html
    assert "onclick=" not in html

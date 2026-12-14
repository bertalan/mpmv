"""ORD.17: the checkout legal step (owner decision D-40, counsel variant A).

Done-when: per-seller recap with the link to the terms version in force; box 1 mandatory and
unticked for every buyer, enforced on the server; the order keeps the platform version, one
version per seller and the time; the privacy notice is a link, never a box; box 2 only for a
business buyer when the operator is established in Italy or a seller in the cart is established
in Italy or chooses Italian law (never for a consumer, never a literal country); courts; the
button names the obligation to pay; the confirmation email carries the terms as text.
"""

import datetime as dt
import html as html_lib
import re
from typing import Any

import pytest
from django.test import Client
from django.urls import reverse
from wagtail.models import Locale  # noqa: F401  (the primary locale exists in the test database)

from apps.cms.models import LegalPage
from apps.cms.tests.factories import LegalPageFactory
from apps.core.i18n import primary_language
from apps.core.models import OutboxEmail, PlatformOperator
from apps.orders import legal
from apps.orders.models import Order
from apps.orders.tests.integration.test_checkout_views import (  # noqa: F401 (fixtures)
    DETAILS,
    NBSP,
    PAY_NOW,
    T,
    add,
    commission,
    eur,
    post_review,
    sign_off_details,
    tax_setup,
    vendor,
    with_cart,
)
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import SalesTermsVersionFactory
from tests.i18n import translated

pytestmark = pytest.mark.django_db

BUSINESS: dict[str, str] = {
    "is_business": "on",
    "company": "Acme GmbH",
    "vat_id": "DE123456789",
    "country": "DE",
}
SALES_TERMS_LINK = "Sales terms of %(name)s (version %(number)s of %(date)s), print or download"
BOX1 = {"accept_terms": "on"}
BOX2 = {"accept_terms": "on", "accept_onerous": "on"}
PLATFORM_CLAUSES = [{"article": "12", "title": "Competent court of the operator"}]


@pytest.fixture(autouse=True)
def vies_down(settings: Any) -> None:
    settings.VIES_CLIENT = "apps.tax.tests.fakes.DownViesClient"  # the VIES result must not matter


def publish_terms(
    clauses: list[dict[str, str]] | None = None, body: str = "Platform terms text"
) -> LegalPage:
    page = LegalPageFactory.create(
        kind=LegalPage.Kind.TERMS,
        effective_date=dt.date(2026, 1, 1),
        body=[("paragraph", f"<p>{body}</p>")],
        onerous_clauses=clauses if clauses is not None else PLATFORM_CLAUSES,
    )
    page.save_revision().publish()
    page.refresh_from_db()
    return page


def seller(
    name: str, *, country: str = "IT", law: str = "IT", identity: bool = False, **terms: Any
) -> Vendor:
    """`identity` gives a full legal identity: registered address and phone (CMP.41)."""
    found = vendor(name, italian_company=True) if identity else vendor(name)
    if country != "IT":
        Vendor.objects.filter(pk=found.pk).update(country=country, registered_country=country)
        found.refresh_from_db()
    terms.setdefault("clauses", [{"article": "7", "title": f"Liability of {name}"}])
    SalesTermsVersionFactory.create(
        vendor=found, governing_law=law, body=f"Terms of {name}", **terms
    )
    return found


def operator(country: str) -> None:
    PlatformOperator.objects.update(country=country)


def review(client: Client, **details: str) -> str:
    sign_off_details(client, **details)
    response = client.get(reverse("orders:review"))
    assert response.status_code == 200
    return str(response.content.decode())


def place(client: Client, boxes: dict[str, str]) -> Any:
    return post_review(client, boxes)


def checkboxes(html: str) -> list[str]:
    """The checkboxes of the review form (the cookie banner has its own)."""
    start = html.index(f'action="{reverse("orders:review")}"')
    form = html[start : html.index("</form>", start)]
    return re.findall(r'<input type="checkbox" id="([^"]+)"', form)


# --- Recap, box 1, the order's snapshot -----------------------------------------------------


def test_each_seller_has_a_recap_block_with_a_link_to_the_terms_version_in_force(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    cart = with_cart(client)
    alpha, beta = seller("Alpha Shop"), seller("Beta Shop")
    add(cart, alpha, "30.00", "Blue vase")
    add(cart, beta, "20.00", "Red cup")
    html = review(client)
    assert html.count('class="legal-recap__seller"') == 2
    for shop in (alpha, beta):
        label = translated(SALES_TERMS_LINK).split("%(date)s")[0]
        link = re.search(
            r'<a href="(/[^"]*terms/[^"]+)"[^>]*>'
            + re.escape(label % {"name": shop.display_name, "number": 1}),
            html,
        )
        assert link, shop.display_name
    assert T("professional seller") in html
    assert T("Delivery time") in html
    assert T("Legal guarantee") in html


def _seller_block(html: str, shop: Vendor, css: str) -> str:
    """The block of `shop` among the `css` blocks of the page."""
    blocks = html.split(f'class="{css}')[1:]
    found = [b for b in blocks if shop.display_name in b]
    assert found, shop.display_name
    return html_lib.unescape(found[0])


def test_the_recap_gives_each_seller_address_phone_and_email(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    """CMP.41: the trader's geographic address, telephone and email in each seller block."""
    publish_terms()
    cart = with_cart(client)
    alpha = seller("Alpha Shop", identity=True)
    assert alpha.phone
    assert alpha.registered_city
    beta = seller("Beta Shop", identity=True)
    Vendor.objects.filter(pk=beta.pk).update(phone="")  # the phone is optional
    add(cart, alpha, "30.00", "Blue vase")
    add(cart, beta, "20.00", "Red cup")
    html = review(client)
    with_phone = _seller_block(html, alpha, "legal-recap__seller")
    assert f"{alpha.registered_postal_code} {alpha.registered_city}" in with_phone
    assert T("Phone") in with_phone
    assert alpha.phone in with_phone
    assert alpha.contact_email in with_phone
    without = _seller_block(html, beta, "legal-recap__seller")
    assert T("Phone") not in without  # no phone given: the line is left out, never invented
    assert beta.contact_email in without


def test_the_confirmation_page_gives_the_seller_details_per_seller(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    """CMP.41: the withdrawal text points to the order confirmation for the seller's details."""
    publish_terms()
    cart = with_cart(client)
    alpha = seller("Alpha Shop", identity=True)
    assert alpha.phone
    assert alpha.registered_city
    beta = seller("Beta Shop", identity=True)
    Vendor.objects.filter(pk=beta.pk).update(phone="")  # the phone is optional
    add(cart, alpha, "30.00", "Blue vase")
    add(cart, beta, "20.00", "Red cup")
    review(client)
    place(client, BOX1)
    page = client.get(reverse("orders:confirmation")).content.decode()
    assert page.count('class="seller-details') == 2
    first = _seller_block(page, alpha, "seller-details")
    assert alpha.legal_name in first
    assert f"{alpha.registered_street} {alpha.registered_street_number}" in first
    assert alpha.phone in first
    assert alpha.contact_email in first
    second = _seller_block(page, beta, "seller-details")
    assert T("Phone") not in second
    assert beta.contact_email in second


def test_the_order_cannot_be_placed_without_box_1_and_nothing_is_saved(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    add(with_cart(client), seller("Alpha Shop"), "30.00")
    html = review(client)
    assert checkboxes(html) == ["accept-terms"]
    assert 'id="accept-terms" name="accept_terms" required' in html
    assert "checked" not in re.search(r'<input type="checkbox" id="accept-terms"[^>]*>', html)[0]  # type: ignore[index]
    refused = place(client, {})
    assert refused.status_code == 200
    assert (
        T("Tick the box to accept the terms before you place the order.")
        in refused.content.decode()
    )
    assert not Order.objects.exists()
    assert place(client, {"accept_terms": "off"}).status_code == 200
    assert not Order.objects.exists()


def test_the_order_keeps_the_platform_version_one_version_per_seller_and_the_time(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    page = publish_terms()
    cart = with_cart(client)
    alpha, beta = seller("Alpha Shop"), seller("Beta Shop")
    add(cart, alpha, "30.00", "Blue vase")
    add(cart, beta, "20.00", "Red cup")
    review(client)
    assert place(client, BOX1).status_code == 302
    order = Order.objects.get()
    kept = order.terms_acceptance
    assert order.terms_accepted_at is not None
    version = page.versions.get()
    assert kept["platform"]["version_id"] == version.pk
    assert kept["platform"]["number"] == 1
    assert len(kept["platform"]["sha256"]) == 64
    by_vendor = {entry["vendor"]: entry for entry in kept["sellers"]}
    assert set(by_vendor) == {str(alpha.public_id), str(beta.public_id)}
    for shop in (alpha, beta):
        stored = shop.sales_terms_in_force.version
        entry = by_vendor[str(shop.public_id)]
        assert entry["version_id"] == stored.pk
        assert entry["content_hash"] == stored.content_hash
    assert kept["box1"] is True
    assert kept["accepted_at"]


def test_a_new_terms_version_after_the_order_does_not_change_what_the_order_kept(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    shop = seller("Alpha Shop")
    add(with_cart(client), shop, "30.00")
    review(client)
    place(client, BOX1)
    order = Order.objects.get()
    first = order.terms_acceptance["sellers"][0]["version_id"]
    SalesTermsVersionFactory.create(vendor=shop, body="Second version")
    order.refresh_from_db()
    assert order.terms_acceptance["sellers"][0]["version_id"] == first


def test_the_privacy_notice_is_a_link_never_a_box(client: Client, commission: None) -> None:  # noqa: F811
    privacy = LegalPageFactory.create(
        kind=LegalPage.Kind.PRIVACY,
        title="Privacy",
        slug="privacy",
        effective_date=dt.date(2026, 1, 1),
    )
    privacy.save_revision().publish()
    publish_terms()
    add(with_cart(client), seller("Alpha Shop"), "30.00")
    html = review(client)
    assert re.search(
        r'<a href="/[^"]*privacy[^"]*"[^>]*>' + re.escape(T("Privacy notice")) + "</a>", html
    )
    assert checkboxes(html) == ["accept-terms"]  # the only box is box 1
    assert not re.search(r'name="[^"]*privacy[^"]*"', html)


def test_the_button_names_the_obligation_to_pay_and_the_total(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    add(with_cart(client), seller("Alpha Shop"), "100.00")
    html = review(client)
    assert T(PAY_NOW, total=eur("134.08").split(NBSP)[1]) in html
    assert T("Place order") not in html
    assert T("Complete order") not in html


# --- Box 2: the full matrix --------------------------------------------------------------------


def test_a_consumer_never_sees_box_2_also_with_an_italian_seller_on_an_italian_operator(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    operator("IT")
    add(with_cart(client), seller("Alpha Shop"), "30.00")
    html = review(client)
    assert checkboxes(html) == ["accept-terms"]
    assert (
        T("Specific approval of onerous clauses (articles 1341 and 1342 of the Italian Civil Code)")
        not in html
    )
    assert place(client, BOX1).status_code == 302  # box 2 is not required of a consumer


def test_a_business_with_an_unverified_vat_number_sees_box_2_and_must_tick_it(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    operator("IT")
    add(with_cart(client), seller("Alpha Shop"), "30.00")
    html = review(client, **BUSINESS)
    assert client.session["checkout_state"]["vat_ok"] is False  # VIES did not confirm it
    assert checkboxes(html) == ["accept-terms", "accept-onerous"]
    assert (
        T("Article %(article)s: %(title)s", article="12", title="Competent court of the operator")
        in html
    )
    assert T("Article %(article)s: %(title)s", article="7", title="Liability of Alpha Shop") in html
    refused = place(client, BOX1)
    assert refused.status_code == 200
    assert not Order.objects.exists()
    assert (
        T("Tick the second box to approve the listed clauses before you place the order.")
        in refused.content.decode()
    )
    assert place(client, BOX2).status_code == 302
    box2 = Order.objects.get().terms_acceptance["box2"]
    assert box2["shown"]
    assert box2["accepted"]
    assert any("Competent court of the operator" in line for line in box2["text"])
    assert any("Liability of Alpha Shop" in line for line in box2["text"])


def test_a_foreign_operator_and_a_foreign_seller_show_no_box_2_to_a_business(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    operator("DE")
    add(with_cart(client), seller("Alpha Shop", country="DE", law="DE"), "30.00")
    html = review(client, **BUSINESS)
    assert checkboxes(html) == ["accept-terms"]
    assert place(client, BOX1).status_code == 302
    assert Order.objects.get().terms_acceptance["box2"] == {
        "shown": False,
        "accepted": False,
        "text": [],
    }


def test_a_foreign_operator_lists_only_the_italian_sellers_of_the_cart(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    operator("DE")
    cart = with_cart(client)
    add(cart, seller("Italian Shop"), "30.00", "Blue vase")
    add(cart, seller("German Shop", country="DE", law="DE"), "20.00", "Red cup")
    add(cart, seller("Chosen Shop", country="DE", law="IT"), "10.00", "Green jug")
    html = review(client, **BUSINESS)
    assert checkboxes(html) == ["accept-terms", "accept-onerous"]
    assert "Liability of Italian Shop" in html
    assert "Liability of Chosen Shop" in html  # a foreign seller whose terms choose Italian law
    assert "Liability of German Shop" not in html
    assert "Competent court of the operator" not in html  # the operator is not Italian


def test_an_italian_operator_lists_its_own_clauses_for_a_business_buying_from_abroad(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    operator("IT")
    add(with_cart(client), seller("German Shop", country="DE", law="DE"), "30.00")
    html = review(client, **BUSINESS)
    assert checkboxes(html) == ["accept-terms", "accept-onerous"]
    assert "Competent court of the operator" in html
    assert "Liability of German Shop" not in html


# --- Courts ------------------------------------------------------------------------------------


def test_a_consumer_sees_the_court_of_residence_and_a_business_the_seller_court(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    add(with_cart(client), seller("Alpha Shop", b2b_court="Milano"), "30.00")
    consumer = review(client)
    assert T("the court of your own place of residence") in consumer
    assert T("Court of %(court)s", court="Milano") not in consumer
    business = review(client, **BUSINESS)
    assert T("Court of %(court)s", court="Milano") in business
    assert T("the court of your own place of residence") not in business


# --- A seller without terms, a site without platform terms -------------------------------------


def test_a_seller_without_terms_is_shown_as_such_and_does_not_block_the_order(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    add(with_cart(client), vendor("Plain Shop"), "30.00")  # no terms version, setting off
    html = review(client)
    assert T("No seller terms published.") in html
    assert place(client, BOX1).status_code == 302
    entry = Order.objects.get().terms_acceptance["sellers"][0]
    assert entry["version_id"] is None


def test_without_a_published_customer_terms_page_the_step_still_works(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    add(with_cart(client), seller("Alpha Shop"), "30.00")
    review(client)
    assert place(client, BOX1).status_code == 302
    assert Order.objects.get().terms_acceptance["platform"] is None


# --- The confirmation email --------------------------------------------------------------------


def test_the_confirmation_email_carries_the_terms_text_in_the_versions_of_the_order(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms(body="Marketplace terms: exact words")
    shop = seller("Alpha Shop")
    add(with_cart(client), shop, "30.00")
    review(client)
    place(client, BOX1)
    SalesTermsVersionFactory.create(vendor=shop, body="A later version, not accepted")
    email = OutboxEmail.objects.get(template_key="orders.order_received")
    context = email.context_data
    assert "Marketplace terms: exact words" in context["terms"]["platform"]["text"]
    assert context["terms"]["sellers"][0]["text"] == "Terms of Alpha Shop"
    from apps.core.services import render_email

    rendered = render_email("orders.order_received", "en", context)
    assert "Marketplace terms: exact words" in rendered.text_body
    assert "Terms of Alpha Shop" in rendered.text_body
    assert "A later version" not in rendered.text_body
    assert "Terms of Alpha Shop" in rendered.html_body  # also in the HTML part


def test_the_step_texts_are_built_from_the_pure_rules_only(client: Client) -> None:
    """`build_step` for a consumer lists no clause group whatever the parties are."""
    step = legal.build_step([], language=primary_language(), business=False)
    assert not step.box2_required
    assert step.sellers == []
    assert NBSP
    assert DETAILS


# --- ORD.17b: follow-ups -----------------------------------------------------------------------


def stamps(html: str) -> dict[str, str]:
    return dict(re.findall(r'<input type="hidden" name="(terms_[^"]+)" value="([^"]*)"', html))


def test_a_version_published_between_render_and_submit_re_renders_and_places_nothing(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    shop = seller("Alpha Shop")
    add(with_cart(client), shop, "30.00")
    html = review(client)
    seen = stamps(html)
    assert set(seen) == {"terms_platform", f"terms_seller_{shop.public_id}"}
    SalesTermsVersionFactory.create(vendor=shop, body="Published while the buyer read")
    response = client.post(reverse("orders:review"), {**seen, **BOX1})
    assert response.status_code == 200
    assert not Order.objects.exists()
    page = response.content.decode()
    assert (
        T(
            "The terms changed while you were checking out. Read the new versions and tick the "
            "boxes again to place the order."
        )
        in page
    )
    assert stamps(page) != seen  # the page now carries the new version
    second_version = translated(SALES_TERMS_LINK).split("%(date)s")[0]
    assert second_version % {"name": shop.display_name, "number": 2} in page
    assert "checked" not in re.search(r'<input type="checkbox" id="accept-terms"[^>]*>', page)[0]  # type: ignore[index]
    assert client.post(reverse("orders:review"), {**stamps(page), **BOX1}).status_code == 302
    entry = Order.objects.get().terms_acceptance["sellers"][0]
    assert entry["number"] == 2


def test_a_new_platform_version_or_missing_stamps_also_place_nothing(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    page = publish_terms()
    add(with_cart(client), seller("Alpha Shop"), "30.00")
    seen = stamps(review(client))
    assert client.post(reverse("orders:review"), BOX1).status_code == 200  # no stamps at all
    page.body = [("paragraph", "<p>A newer platform text</p>")]
    page.effective_date = dt.date(2026, 6, 1)
    page.save_revision().publish()
    assert page.versions.count() == 2
    assert client.post(reverse("orders:review"), {**seen, **BOX1}).status_code == 200
    assert not Order.objects.exists()


def ticked(html: str) -> list[str]:
    return re.findall(r'<input type="checkbox" id="(accept-[^"]+)"[^>]* checked', html)


def test_the_ticks_survive_the_htmx_shipping_change(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    operator("IT")
    shop = seller("Alpha Shop")
    add(with_cart(client), shop, "30.00")
    review(client, **BUSINESS)
    posted = dict(BOX2)
    fragment = client.post(reverse("orders:shipping"), posted, HTTP_HX_REQUEST="true")
    assert ticked(fragment.content.decode()) == ["accept-terms", "accept-onerous"]
    unticked = client.post(reverse("orders:shipping"), {}, HTTP_HX_REQUEST="true")
    assert ticked(unticked.content.decode()) == []


def test_the_ticks_survive_the_no_js_update_shipping_path_once(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    publish_terms()
    shop = seller("Alpha Shop")
    add(with_cart(client), shop, "30.00")
    review(client)
    response = client.post(reverse("orders:shipping"), BOX1)
    assert response.status_code == 302
    assert ticked(client.get(reverse("orders:review")).content.decode()) == ["accept-terms"]
    assert ticked(client.get(reverse("orders:review")).content.decode()) == []  # one render only


def test_terms_acceptance_is_not_editable_and_cannot_change_after_placement(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    from django import forms
    from django.contrib import admin

    from apps.orders.models import TermsAcceptanceLocked

    assert Order._meta.get_field("terms_acceptance").editable is False
    assert "terms_acceptance" not in forms.modelform_factory(Order, fields="__all__").base_fields
    if Order in admin.site._registry:
        assert "terms_acceptance" not in admin.site._registry[Order].get_fields(None)  # type: ignore[arg-type]
    publish_terms()
    add(with_cart(client), seller("Alpha Shop"), "30.00")
    review(client)
    place(client, BOX1)
    order = Order.objects.get()
    order.terms_acceptance = {**order.terms_acceptance, "box1": False}
    with pytest.raises(TermsAcceptanceLocked):
        order.save()
    with pytest.raises(TermsAcceptanceLocked):
        order.save(update_fields=["terms_acceptance"])
    order.refresh_from_db()
    assert order.terms_acceptance["box1"] is True
    order.payment_intent_ref = "pi_other"
    order.save()  # an unrelated save is fine


def test_the_acceptance_snapshots_the_vendor_name_and_the_email_links_the_accepted_version(
    client: Client,
    commission: None,  # noqa: F811
) -> None:
    from django.core import signing  # noqa: F401

    publish_terms()
    shop = seller("Alpha Shop")
    add(with_cart(client), shop, "30.00")
    review(client)
    place(client, BOX1)
    order = Order.objects.get()
    assert order.terms_acceptance["sellers"][0]["vendor_name"] == "Alpha Shop"
    Vendor.objects.filter(pk=shop.pk).update(display_name="Renamed Shop")
    SalesTermsVersionFactory.create(vendor=shop, body="A later version")  # supersedes version 1
    from apps.core.services import render_email

    context = OutboxEmail.objects.get(template_key="orders.order_received").context_data
    entry = context["terms"]["sellers"][0]
    assert entry["name"] == "Alpha Shop"  # the name at acceptance time
    assert entry["url"].startswith("http")
    path = entry["url"].split("/", 3)[3]
    page = Client().get("/" + path)
    assert page.status_code == 200  # the superseded version stays readable
    assert "Terms of Alpha Shop" in page.content.decode()
    assert "A later version" not in page.content.decode()
    rendered = render_email("orders.order_received", "en", context)
    assert entry["url"] in rendered.text_body
    assert entry["url"] in rendered.html_body
    from apps.vendors import terms_services

    first = shop.sales_terms_versions.get(body="Terms of Alpha Shop")
    assert Client().get(terms_services.terms_url(first)).status_code == 404

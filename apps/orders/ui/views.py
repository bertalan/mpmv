"""Cart and checkout pages (ORD.5): thin adapters over the cart services, `build_checkout` and
`place_order`.

Steps: cart, details (address, and for a business the company and VAT id, checked with VIES),
review (shipping per vendor package, totals, "place order"), then the confirmation. A page is
placeable only when `build_checkout` says so; the buttons never offer what the preview refuses.
The confirmation page is also the payment page (PAY.1): Stripe.js confirms the payment in the
browser, so no card data reaches this server; the webhook marks the order paid (PAY.2).

Protection of the public POSTs: CSRF (middleware); the details and the order placement are
behind Turnstile and a per-IP budget (the VIES lookup and the stock hold are the costly parts);
the cart and shipping updates have a per-IP budget and write nothing but the visitor's own
cart or session. Pages are never cached or indexed.
"""

import datetime as dt
import math
import uuid
from typing import Any

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.formats import number_format
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.views.decorators.csp import csp_override
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.captcha import captcha_passes
from apps.accounts.models import User
from apps.cart import services as cart_services
from apps.cart.models import Cart
from apps.cart.session import current_cart
from apps.catalog.models import Product
from apps.core import translations
from apps.core.audit import audit_context
from apps.core.http import client_ip
from apps.core.privacy import keyed_hash
from apps.core.public_forms import Protection, public_form
from apps.core.services import consume_rate_limit
from apps.orders import engine, legal
from apps.orders.checkout import build_checkout
from apps.orders.models import Order
from apps.orders.services import (
    PAID_OR_LATER,
    CheckoutClosed,
    CheckoutPreview,
    OrderRefused,
    PaymentInProgress,
    PaymentMismatch,
    PaymentUnavailable,
    payment_client_secret,
    place_order,
    start_payment,
)
from apps.tax import engine as tax_engine
from apps.tax import prices as tax_prices
from apps.tax import services as tax_services
from apps.tax.models import VatValidation
from apps.vendors import services as vendor_services
from apps.vendors.models import Vendor

from . import present, state
from .forms import MAX_BODY_BYTES, CheckoutDetailsForm, address_digest, vat_country

RATE_WINDOW = dt.timedelta(hours=1)
CART_LIMIT = 600  # cart and shipping updates per address and hour
DETAILS_LIMIT = 40  # details submissions (each may ask VIES) per address and hour
PLACE_LIMIT = 20  # order placements (each holds stock) per address and hour


def _private(response: HttpResponse) -> HttpResponse:
    response["Referrer-Policy"] = "strict-origin"
    response["X-Robots-Tag"] = "noindex, nofollow"
    add_never_cache_headers(response)
    return response


def _page(
    request: HttpRequest, template: str, context: dict[str, Any], status: int = 200
) -> HttpResponse:
    return _private(render(request, template, context, status=status))


def _too_many(wait: dt.timedelta) -> HttpResponse:
    seconds = str(max(1, math.ceil(wait.total_seconds())))
    response = HttpResponse(
        _("Too many requests from this address. Try again later."),
        status=429,
        headers={"Retry-After": seconds},
    )
    return _private(response)


def _budget(request: HttpRequest, name: str, limit: int) -> dt.timedelta:
    ip = keyed_hash(client_ip(request) or "unknown", purpose="checkout-ip")
    return consume_rate_limit(f"checkout:{name}:{ip}", limit=limit, window=RATE_WINDOW)


def _htmx(request: HttpRequest) -> bool:
    return request.headers.get("HX-Request") == "true"


def _steps(current: int) -> dict[str, Any]:
    return {
        "steps": [
            {"label": _("Cart"), "url": reverse("orders:cart")},
            {"label": _("Details"), "url": reverse("orders:checkout")},
            {"label": _("Review and pay"), "url": reverse("orders:review")},
        ],
        "current_step": current,
    }


def _vendors(cart: Cart) -> dict[int, Vendor]:
    return {
        line.product.vendor_id: line.product.vendor
        for line in cart.lines.select_related("product__vendor")
    }


def _customer(request: HttpRequest) -> User | None:
    user = request.user
    return user if user.is_authenticated and isinstance(user, User) else None


def _preview(request: HttpRequest, cart: Cart, data: dict[str, Any]) -> CheckoutPreview:
    address = data.get("address")
    vendors = _vendors(cart)
    validation = None
    # D-28: the answer backs the reverse charge only for the vendors it was checked as.
    validation_pk = state.vat_validation_for(data, vendors) if data.get("business") else None
    if validation_pk is not None:
        validation = VatValidation.objects.filter(pk=validation_pk).first()
    snapshots = state.commission_snapshots(vendors)
    return build_checkout(
        cart,
        address if isinstance(address, dict) else {},
        email=str(data.get("email") or ""),
        language=get_language() or "en",
        customer=_customer(request),
        customer_name=str((address or {}).get("name") or "") if isinstance(address, dict) else "",
        customer_vat=validation,
        shipping_choices=state.shipping_choices(data),
        commission_snapshots=snapshots,
        prices=cart_services.price_check(request),  # before the address: the shop's estimate
        province_confirmed=_province_confirmed(data),
    )


def _province_confirmed(data: dict[str, Any]) -> bool:
    """ORD.42: the customer confirmed this very address (its digest), not an earlier one."""
    address = data.get("address")
    if not isinstance(address, dict) or not data.get("province_confirmed"):
        return False
    where = (str(address.get(name) or "") for name in ("country", "postcode", "state"))
    return bool(data["province_confirmed"] == address_digest(*where))


def _ordering_open(preview: CheckoutPreview) -> bool:
    """False while a ready vendor has no commission rule (VEN.2): no order is placed then."""
    return all(item.commission_snapshot for item in preview.vendors)


# --- Cart ------------------------------------------------------------------------------------


def _cart_context(request: HttpRequest, cart: Cart | None, status: str = "") -> dict[str, Any]:
    context: dict[str, Any] = {"status": status, "empty": True, **_steps(1)}
    if cart is None or not cart.lines.exists():
        return context
    preview = _preview(request, cart, state.load(request))
    packages = present.package_views(preview, cart, _vendors(cart), request=request)
    # The address is fixed on the details step (ORD.42: a contradicting province too), so the
    # cart page neither shows nor stops on it.
    address_codes = (engine.ADDRESS_MISSING, engine.ADDRESS_MISMATCH)
    cart_messages = present.cart_blocks(preview, hide=address_codes)
    context.update(
        empty=False,
        packages=packages,
        cart_messages=cart_messages,
        address_known=not any(b.code in address_codes for b in preview.blocks),
        order=present.order_totals(preview, request=request),
        can_continue=not cart_messages
        and not any(
            p.messages or p.quote_url or any(ln.problem for ln in p.lines) for p in packages
        ),
    )
    return context


def _apply_cart_changes(request: HttpRequest, cart: Cart) -> list[str]:
    """Apply `remove` and the `qty_<id>` fields; the problems found, in words."""
    problems: list[str] = []
    lines = {str(line.public_id): line for line in cart.lines.select_related("product")}
    removed = request.POST.get("remove", "")
    if removed in lines:
        cart_services.remove_line(lines.pop(removed))
        return problems
    for public_id, line in lines.items():
        raw = request.POST.get(f"qty_{public_id}")
        if raw is None:
            continue
        try:
            quantity = int(raw)
        except ValueError:
            problems.append(_("Enter a whole number as the quantity."))
            continue
        if quantity == line.quantity:
            continue
        try:
            cart_services.set_line_quantity(line, quantity)
        except ValidationError as error:
            problems.extend(error.messages)
    return problems


@public_form(
    protection=Protection.ALLOW,
    purpose="Cart: change a quantity or remove a line",
    task="ORD.5",
    reason=(
        "it changes only the visitor's own guest or user cart, found from the session, and "
        "calls nothing external"
    ),
    rate_limit="per IP (cart budget)",
)
@require_http_methods(["GET", "POST"])
def cart_page(request: HttpRequest) -> HttpResponse:
    cart = current_cart(request)
    if request.method == "POST":
        if cart is None:
            return redirect("orders:cart")
        wait = _budget(request, "cart", CART_LIMIT)
        if wait:
            return _too_many(wait)
        problems = _apply_cart_changes(request, cart)
        if not _htmx(request):
            for problem in problems:
                messages.warning(request, problem)
            return _private(HttpResponseRedirect(reverse("orders:cart")))
        status = " ".join(problems) or _("Cart updated.")
        context = {**_cart_context(request, cart, status), "partial": True}
        return _page(request, "orders/_cart_body.html", context)
    return _page(request, "orders/cart.html", _cart_context(request, cart))


def _product_title(product: Product, language: str) -> str:
    shown = translations.resolve(product.translations.all(), language).translation
    return shown.title if shown is not None else product.sku


@require_GET
def cart_mini(request: HttpRequest) -> HttpResponse:
    """The cart as a small fragment for the ride mini-cart (THM.15): the count and the lines.

    No shipping or tax quote, no layout, no flash messages (the messages storage is never
    touched, so a message queued for the next page stays queued); it creates no cart or session.
    """
    cart = current_cart(request)
    lines: list[present.LineView] = []
    if cart is not None:
        language = get_language() or "en"
        for line in cart.lines.select_related("product__vendor", "variant"):
            net = cart_services.line_unit_price(line)
            unit, total = (
                present.line_prices(
                    net,
                    line.quantity,
                    line.product.fiscal_category,
                    vendor=line.product.vendor,
                    request=request,
                )
                if net is not None
                else (None, None)
            )
            lines.append(
                present.LineView(
                    id=str(line.public_id),
                    name=_product_title(line.product, language),
                    unit_price=present.money(unit),
                    quantity=line.quantity,
                    total=present.money(total),
                    variant=line.variant.sku if line.variant is not None else "",
                )
            )
    context = {
        "lines": lines,
        "items": sum(line.quantity for line in lines),
        "cart_url": reverse("orders:cart"),
    }
    return _page(request, "orders/_cart_mini.html", context)


@public_form(
    protection=Protection.ALLOW,
    purpose="Cart: add a product from its page",
    task="ORD.19",
    reason=(
        "it adds only to the visitor's own guest or user cart, found from the session, and "
        "calls nothing external; the sales mode is checked again on the server"
    ),
    rate_limit="per IP (cart budget)",
)
@require_POST
def cart_add(request: HttpRequest) -> HttpResponse:
    """Add the product (and variant) of a product page's form to the visitor's cart (ORD.19).

    With htmx the answer is a small fragment (the message and the cart count); without it, a
    redirect back to the page with the message, or to the cart after a success.
    """
    wait = _budget(request, "cart", CART_LIMIT)
    if wait:
        return _too_many(wait)
    problems: list[str] = []
    product = _posted_product(request)
    variant = None
    quantity = 1
    try:
        quantity = int(request.POST.get("quantity", "1").strip() or "1")
    except ValueError:
        problems.append(_("Enter a whole number as the quantity."))
    if product is None:
        problems.append(_("We could not find this product."))
    elif not problems:
        sku = request.POST.get("variant", "").strip()
        if sku:
            variant = product.variants.filter(sku=sku).first()
            if variant is None:
                problems.append(_("Choose one of the versions of this product."))
    cart = None
    if product is not None and not problems:
        cart = current_cart(request, create=True)
        try:
            if cart is None:
                raise ValidationError(_("We could not open your cart."))
            prices = cart_services.price_check(request)  # the destination the page priced for
            cart_services.add_to_cart(
                cart, product, variant=variant, quantity=quantity, prices=prices
            )
        except ValidationError as error:
            if getattr(error, "code", None) == cart_services.NO_PRICE:
                problems.append(str(present.NO_PRICE_TO_BUY))
            else:
                problems.extend(error.messages)
    ok = not problems
    count = sum(line.quantity for line in cart.lines.all()) if cart is not None else 0
    if _htmx(request):
        message = " ".join(problems) or _("Added to your cart.")
        context = {"ok": ok, "message": message, "problems": problems, "count": count}
        return _page(request, "orders/_added.html", context)
    if ok:
        messages.success(request, _("Added to your cart."))
        return _private(HttpResponseRedirect(reverse("orders:cart")))
    for problem in problems:
        messages.warning(request, problem)
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        target = reverse("orders:cart")
    return _private(HttpResponseRedirect(target))


def _posted_product(request: HttpRequest) -> Product | None:
    try:
        public_id = uuid.UUID(request.POST.get("product", ""))
    except ValueError:
        return None
    return Product.objects.filter(public_id=public_id).first()


# --- Details (address, business, VIES) -------------------------------------------------------


def _verify_business(
    cart: Cart, vat_id: str, country: str
) -> tuple[VatValidation | None, list[int], str]:
    """Ask VIES, as every vendor of the cart (D-28), and give back the answer that backs the
    reverse charge with the ids of the vendors it covers, or None with the reason in words when
    any vendor lacks the proof."""
    vendors = list(_vendors(cart).values())
    checks = [
        tax_services.verify_vat_number_for_order(country, vat_id, vendor=vendor)
        for vendor in vendors
    ]
    if checks and all(check.verified and check.validation is not None for check in checks):
        return (
            checks[0].validation,
            [vendor.pk for vendor in vendors],
            _("Your VAT number is valid. VAT is not charged where the reverse charge applies."),
        )
    reasons = {check.reason for check in checks if not check.verified}
    if tax_engine.VAT_REASON_INVALID in reasons:
        return (
            None,
            [],
            _("VIES says this VAT number is not valid. VAT is charged on your order."),
        )
    return (
        None,
        [],
        _("We could not confirm your VAT number with VIES now, so VAT is charged on your order."),
    )


def _initial(request: HttpRequest, data: dict[str, Any]) -> dict[str, Any]:
    stored = data.get("address")
    address: dict[str, Any] = stored if isinstance(stored, dict) else {}
    user = _customer(request)
    return {
        "email": data.get("email") or (user.email if user else ""),
        "full_name": address.get("name", ""),
        "line1": address.get("line1", ""),
        "line2": address.get("line2", ""),
        "postcode": address.get("postcode", ""),
        "city": address.get("city", ""),
        "state": address.get("state", ""),
        "country": address.get("country", ""),
        "is_business": bool(data.get("business")),
        "company": address.get("company", ""),
        "vat_id": data.get("vat_id", ""),
    }


def _details_page(
    request: HttpRequest, form: CheckoutDetailsForm, status: int = 200, **extra: Any
) -> HttpResponse:
    return _page(
        request, "orders/checkout.html", {"form": form, **_steps(2), **extra}, status=status
    )


@public_form(
    protection=Protection.CAPTCHA,
    purpose="Checkout details: delivery address and business VAT number",
    task="ORD.5",
    rate_limit="per IP (checkout budget)",
    templates=("orders/checkout.html",),
)
@require_http_methods(["GET", "POST"])
def checkout_page(request: HttpRequest) -> HttpResponse:
    cart = current_cart(request)
    if cart is None or not cart.lines.exists():
        return redirect("orders:cart")
    data = state.load(request)
    if request.method == "GET":
        return _details_page(request, CheckoutDetailsForm(initial=_initial(request, data)))
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = MAX_BODY_BYTES + 1
    if length > MAX_BODY_BYTES:
        return _private(HttpResponse(_("The request is too large."), status=413))
    form = CheckoutDetailsForm(request.POST)
    if not captcha_passes(request):
        form.add_error(None, _("The verification failed. Please reload the page and try again."))
        return _details_page(request, form)
    wait = _budget(request, "details", DETAILS_LIMIT)
    if wait:
        return _too_many(wait)
    if not form.is_valid():
        return _details_page(request, form)
    cleaned = form.cleaned_data
    validation: VatValidation | None = None
    covered: list[int] = []
    note = ""
    if cleaned["is_business"]:
        validation, covered, note = _verify_business(
            cart, cleaned["vat_id"], vat_country(cleaned["vat_id"], cleaned["country"])
        )
    state.save(
        request,
        email=cleaned["email"],
        address=form.address(),
        province_confirmed=form.mismatch_digest if cleaned["address_confirmed"] else "",
        business=bool(cleaned["is_business"]),
        vat_id=cleaned["vat_id"],
        vat_validation=validation.pk if validation is not None else None,
        vat_vendors=covered,
        vat_note=str(note),
        vat_ok=validation is not None,
        shipping={},
    )
    # TAX.12: the shop's prices now use the delivery country's rate, no longer an estimate.
    tax_prices.remember_delivery_address(request, cleaned["country"], cleaned["postcode"])
    return _private(HttpResponseRedirect(reverse("orders:review")))


# --- Review ----------------------------------------------------------------------------------


LEGAL_TICKS_KEY = "legal_ticks"


def _review_context(
    request: HttpRequest, cart: Cart, data: dict[str, Any], **extra: Any
) -> dict[str, Any]:
    preview = _preview(request, cart, data)
    vendors = _vendors(cart)
    packages = present.package_views(preview, cart, vendors, request=request)
    open_ = _ordering_open(preview)
    vat_ok = bool(data.get("vat_ok"))
    vat_note = data.get("vat_note", "")
    if vat_ok and state.vat_validation_for(data, vendors) is None:
        vat_ok = False
        vat_note = _(
            "Your cart changed after we checked your VAT number, so VAT is charged on your "
            "order. Confirm your details again to check it for every seller."
        )
    business = bool(data.get("business")) and bool(str(data.get("vat_id") or "").strip())
    step_vendors = [item.vendor for item in preview.vendors] or list(vendors.values())
    legal_step = legal.build_step(step_vendors, language=get_language() or "en", business=business)
    totals = preview.totals
    return {
        **_steps(3),
        "legal": legal_step,
        "ticks": extra.get("ticks") or {},
        "pay_label": _("Confirm order and pay now – EUR %(total)s")  # noqa: RUF001
        % {
            "total": number_format(totals.grand_total, 2, use_l10n=True, force_grouping=True)
            if totals is not None
            else ""
        },
        "packages": packages,
        "cart_messages": present.cart_blocks(preview),
        "order": present.order_totals(preview, request=request),
        "placeable": preview.placeable and open_,
        "ordering_closed": preview.placeable and not open_,
        "address": data.get("address") or {},
        "email": data.get("email", ""),
        "vat_note": vat_note,
        "vat_ok": vat_ok,
        "business": bool(data.get("business")),
        "preview": preview,
        **extra,
    }


def _save_shipping(request: HttpRequest, cart: Cart, data: dict[str, Any]) -> dict[str, Any]:
    chosen = dict(data.get("shipping") or {})
    for vendor in _vendors(cart).values():
        key = request.POST.get(f"ship_{vendor.public_id}")
        if key:
            chosen[str(vendor.pk)] = key
    return state.save(request, shipping=chosen)


def _refusal_messages(refused: OrderRefused) -> list[str]:
    texts = {
        "price_changed": _("A price changed while you were checking out. Review the new prices."),
        "unavailable": _("An item is no longer available."),
        "out_of_stock": _("An item went out of stock."),
    }
    seen: list[str] = []
    for reason in refused.reasons:
        message = texts.get(reason.code, _("The order could not be placed."))
        if message not in seen:
            seen.append(message)
    return seen


@public_form(
    protection=Protection.CAPTCHA,
    purpose="Checkout review: place the order (holds stock)",
    task="ORD.5",
    rate_limit="per IP (checkout budget)",
    templates=("orders/review.html",),
)
@require_http_methods(["GET", "POST"])
def review_page(request: HttpRequest) -> HttpResponse:
    cart = current_cart(request)
    data = state.load(request)
    if cart is None or not cart.lines.exists():
        return redirect("orders:cart")
    if not data.get("address"):
        return redirect("orders:checkout")
    if request.method == "GET":
        # The no-JS "Update shipping" round trip keeps the ticks for exactly one render.
        ticks = data.get(LEGAL_TICKS_KEY)
        if ticks:
            state.save(request, **{LEGAL_TICKS_KEY: None})
        return _page(
            request, "orders/review.html", _review_context(request, cart, data, ticks=ticks)
        )
    data = _save_shipping(request, cart, data)
    if not captcha_passes(request):
        context = _review_context(
            request,
            cart,
            data,
            errors=[_("The verification failed. Please reload the page and try again.")],
        )
        return _page(request, "orders/review.html", context)
    wait = _budget(request, "place", PLACE_LIMIT)
    if wait:
        return _too_many(wait)
    preview = _preview(request, cart, data)
    if not preview.placeable or not _ordering_open(preview):
        return _page(request, "orders/review.html", _review_context(request, cart, data))
    context = _review_context(request, cart, data)
    step = context["legal"]
    if legal.versions_changed(step, request.POST):
        # A terms version changed between render and submit: show the new versions, place
        # nothing, leave the boxes unticked (the page holds the new stamps).
        notice = _(
            "The terms changed while you were checking out. Read the new versions and tick the "
            "boxes again to place the order."
        )
        return _page(
            request, "orders/review.html", {**context, "errors": [notice], "legal_errors": True}
        )
    legal_errors = legal.check(step, request.POST)
    if legal_errors:
        return _page(
            request, "orders/review.html", {**context, "errors": legal_errors, "legal_errors": True}
        )
    try:
        order, _changes = place_order(
            preview, ctx=audit_context(request), terms_acceptance=legal.acceptance(step)
        )
    except CheckoutClosed as closed:
        # ORD.10: a kill switch is off; nothing was saved. The message names no vendor.
        context = _review_context(request, cart, data, errors=[closed.customer_message])
        return _page(request, "orders/review.html", context)
    except OrderRefused as refused:
        context = _review_context(request, cart, data, errors=_refusal_messages(refused))
        return _page(request, "orders/review.html", context)
    if order is None:
        raise Http404
    request.session[state.CONFIRMATION_KEY] = str(order.public_id)
    if order.payment_intent_ref:
        request.session[state.PAYMENT_BROWSER_STATE] = order.payment_intent_ref
    else:  # a failed provider call: the page retries; an earlier order's id must not linger
        request.session.pop(state.PAYMENT_BROWSER_STATE, None)
    state.clear(request)
    return _private(HttpResponseRedirect(reverse("orders:confirmation")))


@public_form(
    protection=Protection.ALLOW,
    purpose="Checkout review: choose the shipping option of a vendor package",
    task="ORD.5",
    reason=(
        "it only stores the visitor's choice in their own session and shows the preview; it "
        "writes no row and calls nothing external"
    ),
    rate_limit="per IP (cart budget)",
)
@require_POST
def shipping_choice(request: HttpRequest) -> HttpResponse:
    cart = current_cart(request)
    data = state.load(request)
    if cart is None or not cart.lines.exists() or not data.get("address"):
        return redirect("orders:cart")
    wait = _budget(request, "cart", CART_LIMIT)
    if wait:
        return _too_many(wait)
    data = _save_shipping(request, cart, data)
    ticks = {
        "terms": legal.ticked(request.POST, "accept_terms"),
        "onerous": legal.ticked(request.POST, "accept_onerous"),
    }
    if not _htmx(request):
        state.save(request, **{LEGAL_TICKS_KEY: ticks if any(ticks.values()) else None})
        return _private(HttpResponseRedirect(reverse("orders:review")))
    context = _review_context(request, cart, data, partial=True, ticks=ticks)
    return _page(request, "orders/_review_body.html", context)


# --- Confirmation ----------------------------------------------------------------------------


STRIPE_JS = "https://js.stripe.com"


def _payment_csp() -> dict[str, list[str]]:
    """The payment page's policy: the site's own, plus what Stripe.js needs (it cannot be
    self-hosted). Only this page gets it."""
    base: dict[str, list[str]] = {
        key: list(value) for key, value in settings.SECURE_CSP.items() if isinstance(value, list)
    }
    base["script-src"] = [*base["script-src"], STRIPE_JS]
    base["frame-src"] = [STRIPE_JS, "https://hooks.stripe.com"]
    base["connect-src"] = [*base["connect-src"], "https://api.stripe.com"]
    return base


def _payment_context(request: HttpRequest, order: Order) -> dict[str, Any] | None:
    """What the page needs to confirm the payment in the browser, or None when there is nothing
    to pay (already paid, no provider, or the payments switch is off: the order is kept).

    The session keeps only the payment id; the secret is fetched from the provider on each visit.
    A payment that is not this order's is a 404."""
    if order.state != "awaiting_payment" or not settings.STRIPE_PUBLISHABLE_KEY:
        return None
    if not order.payment_intent_ref:  # the first attempt failed: ask again, never twice
        try:
            start_payment(order, ctx=audit_context(request))
        except CheckoutClosed:
            return None
        order.refresh_from_db()
        if not order.payment_intent_ref:
            return None
    remembered = request.session.get(state.PAYMENT_BROWSER_STATE)
    if remembered and remembered != order.payment_intent_ref:
        raise Http404("This payment is not for this order")
    request.session[state.PAYMENT_BROWSER_STATE] = order.payment_intent_ref
    try:
        secret = payment_client_secret(order)
    except PaymentMismatch as error:
        raise Http404("This payment is not for this order") from error
    except PaymentInProgress:
        return {"in_progress": True}
    except PaymentUnavailable:
        return {"retry": True}
    return {
        "publishable_key": settings.STRIPE_PUBLISHABLE_KEY,
        "client_secret": secret,
        "return_url": request.build_absolute_uri(reverse("orders:confirmation")),
    }


@csp_override(_payment_csp())
@require_http_methods(["GET"])
def confirmation_page(request: HttpRequest) -> HttpResponse:
    public_id = request.session.get(state.CONFIRMATION_KEY)
    if not isinstance(public_id, str):
        raise Http404("No order was just placed")
    order = Order.objects.filter(public_id=public_id).first()
    if order is None:
        raise Http404("No order was just placed")
    if _htmx(request):
        # The "confirming" poll (ORD.17): the order row only, never the provider. Only the
        # webhook moves the order to paid; this answers what it already did.
        paid = order.state in PAID_OR_LATER
        closed = not paid and order.state != "awaiting_payment"
        return _page(
            request,
            "orders/_payment_status.html",
            {"paid": paid, "payment_closed": closed, "polling": not paid and not closed},
        )
    context = {
        "order": order,
        "lines": [
            {"label": _("Goods, excluding VAT"), "amount": present.money(order.goods_net)},
            {"label": _("Shipping, excluding VAT"), "amount": present.money(order.shipping_net)},
            {"label": _("VAT"), "amount": present.money(order.tax_total)},
        ],
        "grand_total": present.money(order.grand_total),
        "paid": order.state in PAID_OR_LATER,
        "payment_closed": order.state not in PAID_OR_LATER and order.state != "awaiting_payment",
        "payment": _payment_context(request, order),
        # CMP.41: the withdrawal information points here for each seller's contact details.
        "sellers": [
            vendor_services.trader_contact(sub.vendor)
            for sub in order.vendor_orders.select_related("vendor").order_by("id")
        ],
    }
    return _page(request, "orders/confirmation.html", context)

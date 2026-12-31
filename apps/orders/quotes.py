"""SHP.9 2/4: the vendor's quote and sending the quote (spec 06 §Quotes).

`submit_vendor_quote` records what one vendor quotes for its own package (shipping and an
optional discount, both net) and moves the request along the diagram of
`apps.shipping.engine`; `send_quote` issues the single-use link that lets the customer pay a
quoted order. `open_quote_link` checks such a link and `expire_quotes` closes the requests
that ran out. The rules are pure functions in `apps.shipping.engine`; the models live here
because a quote hangs on an order (shipping never imports orders).

Only platform staff (the owner or Support) send a quote: a vendor never gets the raw token
(owner decision pending). A link stays valid for one revision: the first edit after sending
revokes it at once, and a request in `quote_revision` stays there until `send_quote`.

Sending recomputes VAT and commission from the order's line snapshots with the quoted shipping
and discount, keeps the result on the link (`QuoteLink.offer`: the order's own amounts are
immutable) and emails it to the customer. It is refused while a vendor of the order has no active
payout account (D-19).

Opening a link changes nothing (a reload or a mail scanner must not use it up): the payment step
marks it used. Not here: the page behind the link and its rate limit (SHP.10).

- The state of the request is locked (`select_for_update`) before it is read, so two vendors
  submitting together count each other's quote and the last one makes the request `ready`.
- A vendor quote is one row per revision of the package; an edit adds the next row, never
  rewrites one. Every step writes `AuditLog` rows (the quote amounts, never the customer).
- Only the HMAC-SHA256 of the token is stored. The token is returned once, to be sent.
"""

import datetime as dt
import secrets
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, cast

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.utils import formats, timezone, translation
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext

from apps.accounts.models import User
from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.services import audit_changes, email_language, enqueue_email
from apps.shipping import engine as quote_engine
from apps.tax.engine import TaxDecision, TaxReason
from apps.vendors.commission import compute_commission
from apps.vendors.engine import PAYOUT_PROVIDER, NoCommissionRule
from apps.vendors.models import Vendor
from apps.vendors.services import has_vendor_permission, payout_ready

from . import engine
from .models import (
    Order,
    OrderLine,
    OrderState,
    PrivacyStatus,
    QuoteLink,
    QuoteRequest,
    QuoteSource,
    ShippingQuote,
    VendorOrder,
)
from .staff_drafts import staff_role  # the platform roles of spec 07 (ORD.22)
from .tz import business_tz

ACTION_QUOTED = "orders.quote.vendor_quoted"
ACTION_SENT = "orders.quote.sent"
ACTION_EXPIRED = "orders.quote.expired"
#: Requests closed per run of the hourly job; the next run takes the rest.
EXPIRY_BATCH = 500
REQUEST_MODEL = "orders.quoterequest"
QUOTE_MODEL = "orders.shippingquote"
LINK_MODEL = "orders.quotelink"
QUOTE_EMAIL = "orders.quote_ready"
#: The page behind the link comes with SHP.10; `mpmv.log_redaction` hides the token.
QUOTE_LINK_PATH = "/account/quote/{token}/"
#: The longest a link may stay valid: 30 days. The default is the spec's 168 hours.
QUOTE_MAX_EXPIRY_HOURS = 720
#: Net amounts above this do not fit the money columns (`DecimalField(12, 2)`).
MAX_AMOUNT = Decimal("9999999999.99")
TOKEN_SALT = "orders-quote-link-token"  # noqa: S105 (a salt, not a credential)


class QuoteRefused(Exception):
    """A quote step that cannot be done; the message is for the person acting."""


@dataclass
class QuoteResult:
    state: quote_engine.QuoteState
    changeset: ChangeSet = field(default_factory=ChangeSet)
    link: QuoteLink | None = None
    token: str = ""  # only `send_quote` sets it, once; the database keeps its hash


def token_digest(token: str) -> str:
    """HMAC-SHA256 of a quote token, keyed on the project secret."""
    return salted_hmac(TOKEN_SALT, token, algorithm="sha256").hexdigest()


def _locked_request(order: Order) -> QuoteRequest:
    found = (
        QuoteRequest.objects.select_for_update(of=("self",))
        .select_related("order")
        .filter(order=order)
        .first()
    )
    if found is None:
        raise QuoteRefused(gettext("This order has no quote request."))
    if found.order.state != OrderState.QUOTE_FLOW:
        raise QuoteRefused(gettext("This order is not waiting for a quote."))
    return found


def _request_snapshot(quote_request: QuoteRequest) -> dict[str, object]:
    return {"state": quote_request.state, "revision": quote_request.revision}


def _revoke_links(order: Order, now: dt.datetime, changeset: ChangeSet) -> list[QuoteLink]:
    """The live links of the order (not used, not revoked): marked revoked in the changeset."""
    live = list(
        QuoteLink.objects.filter(order=order, used_at__isnull=True, revoked_at__isnull=True)
    )
    for link in live:
        changeset.update(
            LINK_MODEL,
            str(link.public_id),
            {"revision": link.revision, "revoked_at": None},
            {"revision": link.revision, "revoked_at": now},
        )
    return live


def link_url(token: str) -> str:
    return str(settings.SITE_BASE_URL).rstrip("/") + QUOTE_LINK_PATH.format(token=token)


def _package_offer(package: VendorOrder, quote: ShippingQuote) -> dict[str, Any]:
    """One vendor's recomputed amounts. The rates are the order's line snapshots; only the
    discount and the quoted shipping are new."""
    lines = sorted(package.lines.all(), key=lambda line: line.pk)
    if not lines or sum(line.net_total for line in lines) != package.goods_net:
        raise ValueError("the lines do not add up to the package")
    priced = engine.quoted_package(
        [
            (
                line.net_total,
                TaxDecision(
                    line.tax_rate,
                    cast(TaxReason, line.tax_reason),
                    None,
                    line.legal_note_key or None,
                    line.vat_nature_code or None,
                ),
            )
            for line in lines
        ],
        shipping_net=quote.shipping_net,
        discount=quote.discount_net,
    )
    sums = priced.totals
    snapshot = dict(package.commission_snapshot or {})
    if not snapshot:
        raise NoCommissionRule("the vendor order has no commission snapshot")
    snapshot.setdefault("promo_label", "")  # optional in the order snapshot
    commission = compute_commission(
        snapshot,
        goods_net=sums.goods_net,
        gross_paid=sums.grand_total,
        shipping_net=sums.shipping_net,
    )
    return {
        "vendor": str(package.vendor.public_id),
        "quote": str(quote.public_id),
        "goods_net": str(sums.goods_net),
        "discount_net": str(quote.discount_net),
        "shipping_net": str(sums.shipping_net),
        "shipping_tax": str(priced.shipping_tax),
        "shipping_tax_portions": [
            {"net": str(p.net), "rate": str(p.rate), "tax": str(p.tax), "reason": p.reason}
            for p in priced.shipping_portions
        ],
        "lines": [
            {
                "line": str(line.public_id),
                "net": str(p.amounts.net),
                "rate": str(p.decision.rate),
                "tax": str(p.amounts.tax),
            }
            for line, p in zip(lines, priced.lines, strict=True)
        ],
        "tax_total": str(sums.tax_total),
        "gross_total": str(sums.grand_total),
        "commission": str(commission.commission),
        "payment_fee": str(commission.payment_fee),
    }


def _offer(packages: list[VendorOrder]) -> dict[str, Any]:
    """The offer of a fully quoted order: the latest quote of each package."""
    latest = {
        quote.vendor_order_id: quote
        for quote in ShippingQuote.objects.filter(vendor_order__in=packages)
        .order_by("vendor_order_id", "-revision")
        .distinct("vendor_order_id")
    }
    if not packages or len(latest) != len(packages):
        raise QuoteRefused(gettext("Every vendor must quote before the quote is sent."))
    try:
        parts = [_package_offer(package, latest[package.pk]) for package in packages]
    except (ValueError, NoCommissionRule) as exc:
        raise QuoteRefused(
            gettext("The amounts of this quote cannot be calculated. Contact Support.")
        ) from exc

    def total(key: str) -> str:
        return str(sum((Decimal(part[key]) for part in parts), Decimal("0.00")))

    totals = {
        "goods_net": total("goods_net"),
        "shipping_net": total("shipping_net"),
        "tax_total": total("tax_total"),
        "grand_total": total("gross_total"),
    }
    return {"packages": parts, "totals": totals}


def _email_context(
    order: Order, packages: list[VendorOrder], link: QuoteLink, token: str
) -> dict[str, Any]:
    """What the customer reads: the items, the amounts and the link; never the commission."""
    with translation.override(email_language(order.language)):
        expires = formats.date_format(
            link.expires_at.astimezone(business_tz(link.expires_at)), "DATETIME_FORMAT"
        )
    return {
        "customer_name": order.customer_name,
        "order_number": order.number,
        "revised": link.revision > 1,
        "link": link_url(token),
        "expires": expires,
        "packages": [
            {
                "seller": package.vendor_snapshot.get("display_name")
                or package.vendor.display_name,
                "items": [
                    {"quantity": line.quantity, "title": line.title, "variant": line.variant_label}
                    for line in sorted(package.lines.all(), key=lambda line: line.pk)
                ],
                "shipping_net": part["shipping_net"],
                "discount_net": part["discount_net"] if Decimal(part["discount_net"]) else "",
            }
            for package, part in zip(packages, link.offer["packages"], strict=True)
        ],
        **link.offer["totals"],
    }


def _check_amount(value: Decimal) -> None:
    if not value.is_finite() or abs(value) > MAX_AMOUNT:
        raise QuoteRefused(gettext("An amount is out of range."))


def _refuse_expired(quote_request: QuoteRequest, now: dt.datetime) -> None:
    state = quote_engine.QuoteState(quote_request.state)
    if quote_engine.quote_expired(state, quote_request.expires_at, now):
        raise QuoteRefused(gettext("This quote request has expired."))


def submit_vendor_quote(
    order: Order,
    vendor: Vendor,
    shipping: Decimal,
    discount: Decimal,
    note: str,
    actor: User,
    *,
    ctx: AuditContext,
    now: dt.datetime | None = None,
    dry_run: bool = False,
) -> QuoteResult:
    """`vendor` quotes the shipping and an optional discount (net) for its own package of
    `order`. The actor must be a member of the vendor with ORDERS; a vendor quotes only its own
    package. The request becomes `quote_partial` until every vendor has quoted, then
    `quote_ready`; a quote after sending is a revision (`quote_revision`), sent again with
    `send_quote`. Amounts round half up to the cent."""
    now = now or timezone.now()
    if not has_vendor_permission(actor, vendor, "orders"):
        raise PermissionDenied(gettext("You cannot quote for this vendor."))
    with transaction.atomic():
        quote_request = _locked_request(order)
        _refuse_expired(quote_request, now)
        package = VendorOrder.objects.filter(order=order, vendor=vendor).first()
        if package is None:
            raise QuoteRefused(gettext("This vendor has no package in this order."))
        _check_amount(shipping)
        _check_amount(discount)
        try:
            quoted = quote_engine.validate_vendor_quote(
                shipping, discount, note, goods_total=package.goods_net
            )
        except quote_engine.InvalidQuote as exc:
            raise QuoteRefused(str(exc)) from exc
        packages = list(VendorOrder.objects.filter(order=order).values_list("pk", flat=True))
        already = set(
            ShippingQuote.objects.filter(vendor_order_id__in=packages).values_list(
                "vendor_order_id", flat=True
            )
        )
        revision = (
            ShippingQuote.objects.filter(vendor_order=package).aggregate(m=Max("revision"))["m"]
            or 0
        ) + 1
        before = quote_engine.QuoteState(quote_request.state)
        try:
            target = quote_engine.state_after_quote(
                before, quoted=len(already | {package.pk}), vendors=len(packages)
            )
        except quote_engine.IllegalQuoteTransition as exc:
            raise QuoteRefused(gettext("This quote can no longer be changed.")) from exc

        row = ShippingQuote(
            vendor_order=package,
            revision=revision,
            shipping_net=quoted.shipping,
            discount_net=quoted.discount,
            note=quoted.note,
            quoted_by=actor,
            source=QuoteSource.VENDOR,
        )
        result = QuoteResult(state=target)
        result.changeset.create(
            QUOTE_MODEL,
            str(row.public_id),
            {
                "order": str(order.public_id),
                "vendor": str(vendor.public_id),
                "revision": revision,
                "shipping_net": quoted.shipping,
                "discount_net": quoted.discount,
                "note": quoted.note,
                "source": row.source,
            },
        )
        snapshot_before = _request_snapshot(quote_request)
        quote_request.state = target.value
        result.changeset.update(
            REQUEST_MODEL,
            str(quote_request.public_id),
            snapshot_before,
            _request_snapshot(quote_request),
        )
        # The first edit after sending makes the link useless at once.
        revoked = (
            _revoke_links(order, now, result.changeset)
            if before is quote_engine.QuoteState.READY
            else []
        )
        if dry_run:
            return result
        row.save()
        quote_request.save(update_fields=["state", "updated_at"])
        for link in revoked:
            QuoteLink.objects.filter(pk=link.pk).update(revoked_at=now)
        audit_changes(result.changeset, ctx=ctx, action=ACTION_QUOTED)
    return result


def send_quote(
    order: Order,
    actor: User,
    *,
    ctx: AuditContext,
    expires_in_h: int = quote_engine.QUOTE_EXPIRY_HOURS,
    now: dt.datetime | None = None,
    dry_run: bool = False,
) -> QuoteResult:
    """Issue the link for the customer to pay the quoted order. Allowed from `quote_ready`
    (first send, or sending again, which revokes the earlier link) and from `quote_revision`
    (the edited quote goes back to `quote_ready` at revision +1 with a new token). Refused until
    every vendor has quoted, and in any other state. Only platform staff (the owner or
    Support) send it; the link is valid for 1 to `QUOTE_MAX_EXPIRY_HOURS` hours. The recomputed
    amounts are kept on the link and emailed to the customer; refused while a vendor has no
    active payout account (D-19)."""
    now = now or timezone.now()
    staff_role(actor)  # before anything is read: a refusal tells a stranger nothing
    if not 1 <= expires_in_h <= QUOTE_MAX_EXPIRY_HOURS:
        raise QuoteRefused(
            gettext("A quote link must stay valid for 1 to %(max)d hours.")
            % {"max": QUOTE_MAX_EXPIRY_HOURS}
        )
    expires_at = quote_engine.quote_expiry(now, expires_in_h)
    with transaction.atomic():
        quote_request = _locked_request(order)
        _refuse_expired(quote_request, now)
        before = quote_engine.QuoteState(quote_request.state)
        if before not in (quote_engine.QuoteState.READY, quote_engine.QuoteState.REVISION):
            raise QuoteRefused(gettext("This quote is not ready to send."))
        current = quote_request.order
        if current.privacy_status != PrivacyStatus.ACTIVE or not current.email:
            raise QuoteRefused(gettext("This order's customer data is no longer kept."))
        packages = list(
            VendorOrder.objects.filter(order=order)
            .select_related("vendor__connected_account")
            .prefetch_related("lines")
            .order_by("pk")
        )
        offer = _offer(packages)
        if not all(payout_ready(package.vendor, provider=PAYOUT_PROVIDER) for package in packages):
            raise QuoteRefused(
                gettext(
                    "A vendor has no active payout account yet: the quote can be sent once it "
                    "is active."
                )
            )
        snapshot_before = {
            **_request_snapshot(quote_request),
            "expires_at": quote_request.expires_at,
        }
        if before is quote_engine.QuoteState.REVISION:
            quote_engine.check_quote_transition(before, quote_engine.QuoteState.READY)
            quote_request.state = quote_engine.QuoteState.READY.value
            quote_request.revision += 1
        quote_request.expires_at = expires_at
        token = secrets.token_urlsafe(32)
        link = QuoteLink(
            order=order,
            token_hash=token_digest(token),
            revision=quote_request.revision,
            expires_at=expires_at,
            offer=offer,
        )
        result = QuoteResult(
            state=quote_engine.QuoteState(quote_request.state), link=link, token=token
        )
        result.changeset.update(
            REQUEST_MODEL,
            str(quote_request.public_id),
            snapshot_before,
            {**_request_snapshot(quote_request), "expires_at": expires_at},
        )
        revoked = _revoke_links(order, now, result.changeset)
        result.changeset.create(
            LINK_MODEL,
            str(link.public_id),
            {
                "order": str(order.public_id),
                "revision": link.revision,
                "expires_at": expires_at,
                "offer": offer,
            },
        )
        if dry_run:
            return result
        for old in revoked:
            QuoteLink.objects.filter(pk=old.pk).update(revoked_at=now)
        quote_request.save(update_fields=["state", "revision", "expires_at", "updated_at"])
        link.save()
        try:
            enqueue_email(
                recipient=current.email,
                template_key=QUOTE_EMAIL,
                language=current.language,
                idempotency_key=f"quote:{link.public_id}",
                order_ref=current.public_id,
                context=_email_context(current, packages, link, token),
            )
        except ValueError as exc:
            raise QuoteRefused(gettext("The link could not be emailed to the customer.")) from exc
        audit_changes(result.changeset, ctx=ctx, action=ACTION_SENT)
    return result


def order_fingerprint(order: Order) -> str:
    """The fingerprint of the order's delivery address and lines, kept on the quote request when
    it is made (SHP.16) and compared when a link is opened."""
    lines = OrderLine.objects.filter(vendor_order__order=order).values_list(
        "sku", "quantity", "unit_price_net"
    )
    return quote_engine.quote_fingerprint(order.shipping_address, lines)


def open_quote_link(token: str, *, now: dt.datetime | None = None) -> Order:
    """The order a quote link opens, for the customer to pay. Refused, always with the same
    message, unless the link is known, neither used nor revoked, at the request's revision, not
    expired, the order is still waiting with the same address and lines, and every vendor can
    still be paid (D-19). Reads only."""
    now = now or timezone.now()
    refused = QuoteRefused(gettext("This quote link is not valid."))
    link = (
        QuoteLink.objects.select_related("order__quote_request")
        .filter(token_hash=token_digest(token), revoked_at__isnull=True)
        .first()
    )
    if link is None:
        raise refused
    order = link.order
    quote_request = getattr(order, "quote_request", None)
    if (
        quote_request is None
        or order.state != OrderState.QUOTE_FLOW
        or order.privacy_status != PrivacyStatus.ACTIVE
        or not quote_engine.link_is_valid(
            quote_engine.QuoteState(quote_request.state),
            link_revision=link.revision,
            current_revision=quote_request.revision,
            expires_at=min(link.expires_at, quote_request.expires_at),
            used=link.used_at is not None,
            now=now,
        )
        or quote_request.fingerprint != order_fingerprint(order)
        or not all(
            payout_ready(package.vendor, provider=PAYOUT_PROVIDER)
            for package in VendorOrder.objects.filter(order=order).select_related(
                "vendor__connected_account"
            )
        )
    ):
        raise refused
    return order


def expire_quotes(now: dt.datetime, *, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Close the open quote requests whose time is over and revoke their links. Each request is
    locked and checked again in its own transaction, so a quote sent meanwhile is left alone.
    The order stays in `quote_flow`. Idempotent."""
    changeset = ChangeSet()
    open_states = [state.value for state in quote_engine.QUOTE_OPEN_STATES]
    due = QuoteRequest.objects.filter(
        state__in=open_states, expires_at__lte=now, order__state=OrderState.QUOTE_FLOW
    )
    for pk in list(due.order_by("expires_at", "pk").values_list("pk", flat=True)[:EXPIRY_BATCH]):
        with transaction.atomic():
            quote_request = (
                due.select_for_update(of=("self",), skip_locked=True)
                .select_related("order")
                .filter(pk=pk)
                .first()
            )
            if quote_request is None:
                continue
            one = ChangeSet()
            before = _request_snapshot(quote_request)
            quote_request.set_state(quote_engine.QuoteState.EXPIRED.value)
            one.update(
                REQUEST_MODEL,
                str(quote_request.public_id),
                before,
                _request_snapshot(quote_request),
            )
            revoked = _revoke_links(quote_request.order, now, one)
            changeset.changes.extend(one.changes)
            if dry_run:
                continue
            quote_request.save(update_fields=["state", "updated_at"])
            QuoteLink.objects.filter(pk__in=[link.pk for link in revoked]).update(revoked_at=now)
            audit_changes(one, ctx=ctx, action=ACTION_EXPIRED)
    return changeset

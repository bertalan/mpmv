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

Opening a link changes nothing (a reload or a mail scanner must not use it up): the payment step
marks it used. Not here: the VAT and commission recompute and the email (slice 3a), the page
behind the link and its rate limit (SHP.10).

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

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext

from apps.accounts.models import User
from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.services import audit_changes
from apps.shipping import engine as quote_engine
from apps.vendors.models import Vendor
from apps.vendors.services import has_vendor_permission, payout_ready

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

ACTION_QUOTED = "orders.quote.vendor_quoted"
ACTION_SENT = "orders.quote.sent"
ACTION_EXPIRED = "orders.quote.expired"
#: Requests closed per run of the hourly job; the next run takes the rest.
EXPIRY_BATCH = 500
REQUEST_MODEL = "orders.quoterequest"
QUOTE_MODEL = "orders.shippingquote"
LINK_MODEL = "orders.quotelink"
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
    Support) send it; the link is valid for 1 to `QUOTE_MAX_EXPIRY_HOURS` hours."""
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
        packages = list(VendorOrder.objects.filter(order=order).values_list("pk", flat=True))
        quoted = set(
            ShippingQuote.objects.filter(vendor_order_id__in=packages).values_list(
                "vendor_order_id", flat=True
            )
        )
        if not packages or quoted != set(packages):
            raise QuoteRefused(gettext("Every vendor must quote before the quote is sent."))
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
            },
        )
        if dry_run:
            return result
        for old in revoked:
            QuoteLink.objects.filter(pk=old.pk).update(revoked_at=now)
        quote_request.save(update_fields=["state", "revision", "expires_at", "updated_at"])
        link.save()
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
            payout_ready(package.vendor)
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

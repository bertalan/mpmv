"""Cart services (spec 07 §7.2, ORD.1): get a cart, add and change lines, merge a guest cart
into the user's cart on sign-in, and group lines by vendor.

The mutating services take `dry_run` and return a ChangeSet, like every service (spec 01). A
cart is a shopper's working list, not a financial or security fact, so they write no AuditLog:
the order placed from it is audited and snapshotted (ORD.2, ORD.4). Request handling (which cart
belongs to this visitor) is in `session.py`.
"""

import datetime as dt
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final, Literal, overload

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpRequest
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Product, Variant
from apps.core.alerts import alert_address
from apps.core.audit import AuditContext, record
from apps.core.changeset import ChangeSet
from apps.core.services import business_tz, enqueue_email
from apps.shipping.engine import HealthReport, ProductRef
from apps.shipping.services import run_health_check
from apps.tax import prices as tax_prices
from apps.vendors import services as vendors
from apps.vendors.models import Vendor

from . import engine
from .models import Cart, CartLine

logger = logging.getLogger(__name__)

CART_MODEL = "cart.cart"
LINE_MODEL = "cart.cartline"
BULK_ADD_ACTION = "cart.lines_added_in_bulk"


def _cart_snapshot(cart: Cart) -> dict[str, Any]:
    return {
        "user": cart.user_id,
        "session_key": cart.session_key,
        "language": cart.language,
        "country_hint": cart.country_hint,
    }


def _line_snapshot(line: CartLine) -> dict[str, Any]:
    return {
        "cart": str(line.cart.public_id),
        "product": line.product_id,
        "variant": line.variant_id,
        "quantity": line.quantity,
        "added_price_net": line.added_price_net,
    }


def _owner(user: User | None, session_key: str | None) -> dict[str, Any]:
    if (user is None) == (not session_key):
        raise ValueError("A cart belongs to exactly one of a user or a guest session key")
    if user is not None:
        return {"user": user, "session_key": ""}
    return {"user": None, "session_key": session_key}


# --- Getting a cart


def get_cart(*, user: User | None = None, session_key: str | None = None) -> Cart | None:
    """The cart of `user`, or the guest cart of `session_key`; None if there is none yet."""
    return Cart.objects.filter(**_owner(user, session_key)).first()


@overload
def get_or_create_cart(
    *,
    user: User | None = None,
    session_key: str | None = None,
    language: str | None = None,
    country_hint: str = "",
    dry_run: Literal[False] = False,
) -> Cart: ...


@overload
def get_or_create_cart(
    *,
    user: User | None = None,
    session_key: str | None = None,
    language: str | None = None,
    country_hint: str = "",
    dry_run: Literal[True],
) -> ChangeSet: ...


def get_or_create_cart(
    *,
    user: User | None = None,
    session_key: str | None = None,
    language: str | None = None,
    country_hint: str = "",
    dry_run: bool = False,
) -> Cart | ChangeSet:
    """The cart of `user` or of the guest `session_key`, created on first use.

    `language` and `country_hint` apply only when the cart is created. With `dry_run=True`
    nothing is written and the result is the ChangeSet: one create of the cart, or empty if the
    cart exists. Otherwise the result is the cart.
    """
    owner = _owner(user, session_key)
    defaults: dict[str, Any] = {"country_hint": country_hint}
    if language:
        defaults["language"] = language
    cart = Cart.objects.filter(**owner).first()
    if cart is not None:
        return ChangeSet() if dry_run else cart
    cart = Cart(**owner, **defaults)
    cart.full_clean(validate_unique=False, validate_constraints=False)  # normalizes the country
    if dry_run:
        changes = ChangeSet()
        changes.create(CART_MODEL, str(cart.public_id), _cart_snapshot(cart))
        return changes
    try:
        with transaction.atomic():
            cart.save()
    except IntegrityError:  # created meanwhile by a concurrent request of the same visitor
        return Cart.objects.get(**owner)
    return cart


# The vendor and its payout account, read with the product: the sales mode buyers get depends
# on both (`vendors.services.effective_sales_mode`, D-19).
_VENDOR_ACCOUNT = "vendor__connected_account"
_LINE_VENDOR_ACCOUNT = "product__vendor__connected_account"


def _touch(cart_id: int) -> None:
    Cart.objects.filter(pk=cart_id).update(updated_at=timezone.now())


# --- Lines


def _purchase_limit(product: Product, variant: Variant | None) -> int:
    """The most units of this item a line may hold; ValidationError if it cannot be bought."""
    if variant is not None and variant.product_id != product.pk:
        raise ValidationError({"variant": "This variant does not belong to the product."})
    error = engine.purchase_error(
        product_status=product.status,
        sales_mode=vendors.effective_sales_mode(product),
        vendor_status=product.vendor.status,
        is_variable=product.kind == Product.Kind.VARIABLE,
        has_variant=variant is not None,
    )
    if error is not None:
        raise ValidationError(error)
    stock = variant if variant is not None else product
    available = engine.available_quantity(product.stock_policy, stock.stock_qty, stock.stock_status)
    return engine.line_limit(available)


def item_limit(product: Product, variant: Variant | None) -> int:
    """The most units of the item a cart line may hold today; ValidationError when it cannot be
    bought (not for sale, vendor paused, on request). 0 means out of stock (ORD.31). The caller
    loads the product with `select_related("vendor__connected_account")`."""
    return _purchase_limit(product, variant)


def _unit_price(product: Product, variant: Variant | None) -> Decimal | None:
    override = variant.price_net_override if variant is not None else None
    return engine.display_unit_price(
        product.price_net, vendors.effective_sales_mode(product), override
    )


def line_unit_price(line: CartLine) -> Decimal | None:
    """The unit net price shown for a cart line now (None when the product has no online price)."""
    return _unit_price(line.product, line.variant)


# The ValidationError code of an item without a price the buyer can see (#757).
NO_PRICE = "no_price"


def price_check(
    request: HttpRequest | None = None, *, country: str | None = None
) -> tax_prices.PriceCheck:
    """The consumer-price test for one destination: `country`, else the one the shop's prices
    use for `request` (the remembered delivery country, the language, the operator). Build it
    once and pass it to `has_price` for every item: the tax tables are read once."""
    return tax_prices.PriceCheck(request, country=country)


def has_price(product: Product, variant: Variant | None, prices: tax_prices.PriceCheck) -> bool:
    """True when the buyer can see a price for the item (TAX.12): a net price, and the VAT the
    checkout will charge for this vendor and destination can be decided.

    Without one (the vendor has no valid tax profile, no rate for the category) the item shows
    no amount, so it cannot go in a cart and its line blocks the checkout (#757). The caller
    loads the product with its vendor."""
    return prices.priced(_unit_price(product, variant), product.fiscal_category, product.vendor)


def _check_price(product: Product, variant: Variant | None, prices: tax_prices.PriceCheck) -> None:
    if not has_price(product, variant, prices):
        raise ValidationError(engine.NO_PRICE_ERROR, code=NO_PRICE)


def _check_quantity(quantity: int, limit: int) -> None:
    error = engine.quantity_error(quantity, limit=limit)
    if error is not None:
        raise ValidationError({"quantity": error})


def add_to_cart(
    cart: Cart,
    product: Product,
    *,
    variant: Variant | None = None,
    quantity: int = 1,
    prices: tax_prices.PriceCheck | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Add `quantity` units of the product (or of its variant) to the cart.

    Adding an item already in the cart adds up the quantities on its line. Refused with a
    ValidationError when the item cannot be bought, has no consumer price for the destination of
    `prices` (default: `price_check()`; code NO_PRICE) or the total exceeds the available stock.
    The line remembers the current display price (`added_price_net`).
    """
    error = engine.count_error(quantity)
    if error is not None:
        raise ValidationError({"quantity": error})
    with transaction.atomic():
        Cart.objects.select_for_update().get(pk=cart.pk)  # one change at a time per cart
        product = Product.objects.select_related(_VENDOR_ACCOUNT).get(pk=product.pk)
        variant = None if variant is None else Variant.objects.get(pk=variant.pk)
        limit = _purchase_limit(product, variant)
        _check_price(product, variant, prices or price_check())
        price = _unit_price(product, variant)
        line = CartLine.objects.filter(cart=cart, product=product, variant=variant).first()
        changeset = ChangeSet()
        if line is None:
            line = CartLine(
                cart=cart,
                product=product,
                variant=variant,
                quantity=quantity,
                added_price_net=price,
            )
            _check_quantity(line.quantity, limit)
            changeset.create(LINE_MODEL, str(line.public_id), _line_snapshot(line))
        else:
            before = _line_snapshot(line)
            line.quantity += quantity
            line.added_price_net = price
            _check_quantity(line.quantity, limit)
            changeset.update(LINE_MODEL, str(line.public_id), before, _line_snapshot(line))
        if not dry_run:
            line.save()
            _touch(cart.pk)
    return changeset


def add_many_to_cart(
    cart: Cart,
    items: Sequence[tuple[Product, Variant | None, int]],
    *,
    ctx: AuditContext,
    prices: tax_prices.PriceCheck | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Add several items at once: `(product, variant, quantity)` each, one cart lock.

    The same rules and result as `add_to_cart` per item (quantities of an item listed twice are
    added up), but the products, variants and existing lines are read in one query each and the
    lines are written in bulk, so the query count does not grow with the number of items (ORD.31).
    All or nothing: one refused item raises ValidationError and nothing is written. A real call
    writes one AuditLog entry (`BULK_ADD_ACTION`) with the product and variant public ids and the
    quantities added, no personal data; a dry run writes none."""
    for _, _, quantity in items:
        error = engine.count_error(quantity)
        if error is not None:
            raise ValidationError({"quantity": error})
    wanted: dict[tuple[int, int | None], int] = {}
    for product, variant, quantity in items:
        key = (product.pk, None if variant is None else variant.pk)
        wanted[key] = wanted.get(key, 0) + quantity
    changeset = ChangeSet()
    if not wanted:
        return changeset
    with transaction.atomic():
        Cart.objects.select_for_update().get(pk=cart.pk)  # one change at a time per cart
        products = Product.objects.select_related(_VENDOR_ACCOUNT).in_bulk(
            {product_id for product_id, _ in wanted}
        )
        variants = Variant.objects.in_bulk({vid for _, vid in wanted if vid is not None})
        existing = {
            (line.product_id, line.variant_id): line for line in CartLine.objects.filter(cart=cart)
        }
        for old in existing.values():
            old.cart = cart  # the snapshot reads it: no query per line
        created: list[CartLine] = []
        updated: list[CartLine] = []
        prices = prices or price_check()
        for (product_id, variant_id), quantity in wanted.items():
            product = products[product_id]
            variant = None if variant_id is None else variants[variant_id]
            limit = _purchase_limit(product, variant)
            _check_price(product, variant, prices)
            price = _unit_price(product, variant)
            line = existing.get((product_id, variant_id))
            if line is None:
                line = CartLine(
                    cart=cart,
                    product=product,
                    variant=variant,
                    quantity=quantity,
                    added_price_net=price,
                )
                _check_quantity(line.quantity, limit)
                changeset.create(LINE_MODEL, str(line.public_id), _line_snapshot(line))
                created.append(line)
            else:
                before = _line_snapshot(line)
                line.quantity += quantity
                line.added_price_net = price
                line.updated_at = timezone.now()
                _check_quantity(line.quantity, limit)
                changeset.update(LINE_MODEL, str(line.public_id), before, _line_snapshot(line))
                updated.append(line)
        if not dry_run:
            CartLine.objects.bulk_create(created)
            CartLine.objects.bulk_update(updated, ["quantity", "added_price_net", "updated_at"])
            _touch(cart.pk)
            record(
                ctx,
                BULK_ADD_ACTION,
                CART_MODEL,
                str(cart.public_id),
                None,
                {
                    "lines": [
                        {
                            "product": str(products[product_id].public_id),
                            "variant": None if vid is None else str(variants[vid].public_id),
                            "quantity": quantity,
                        }
                        for (product_id, vid), quantity in wanted.items()
                    ]
                },
            )
    return changeset


def set_line_quantity(line: CartLine, quantity: int, *, dry_run: bool = False) -> ChangeSet:
    """Set the line's quantity; 0 removes the line. Refused above the available stock."""
    if not engine.is_whole_quantity(quantity):
        raise ValidationError({"quantity": "The quantity must be a whole number."})
    if quantity <= 0:
        return remove_line(line, dry_run=dry_run)
    with transaction.atomic():
        line = CartLine.objects.select_for_update().get(pk=line.pk)
        product = Product.objects.select_related(_VENDOR_ACCOUNT).get(pk=line.product_id)
        limit = _purchase_limit(product, line.variant)
        _check_quantity(quantity, limit)
        changeset = ChangeSet()
        before = _line_snapshot(line)
        line.quantity = quantity
        changeset.update(LINE_MODEL, str(line.public_id), before, _line_snapshot(line))
        if not dry_run and not changeset.is_empty:
            line.save(update_fields=["quantity", "updated_at"])
            _touch(line.cart_id)
    return changeset


def remove_line(line: CartLine, *, dry_run: bool = False) -> ChangeSet:
    """Remove the line from its cart."""
    changeset = ChangeSet()
    changeset.delete(LINE_MODEL, str(line.public_id), _line_snapshot(line))
    if not dry_run:
        with transaction.atomic():
            CartLine.objects.filter(pk=line.pk).delete()
            _touch(line.cart_id)
    return changeset


# --- Merge on sign-in


@dataclass
class CartMerge:
    """The user's cart after the merge (or the cart it would be, on a dry run), the changes,
    and the guest lines whose quantity was capped or that were dropped (tell the customer)."""

    cart: Cart
    changeset: ChangeSet
    adjusted: list[engine.MergedLine] = field(default_factory=list)


def _key(line: CartLine) -> engine.LineKey:
    return engine.LineKey(product_id=line.product_id, variant_id=line.variant_id)


def _state(line: CartLine) -> engine.LineState:
    return engine.LineState(
        key=_key(line), quantity=line.quantity, added_price_net=line.added_price_net
    )


def _limit_or_zero(line: CartLine) -> int:
    try:
        return _purchase_limit(line.product, line.variant)
    except ValidationError:
        return 0


def merge_carts(guest: Cart, user: User, *, dry_run: bool = False) -> CartMerge | None:
    """Merge the guest cart into `user`'s cart, when the visitor signs in.

    The line rule is `engine.merge_lines`: same lines add up, guest-only lines move, every
    merged line is capped at its stock, and lines that can no longer be bought are dropped. If
    the user has no cart yet, the guest cart becomes theirs. Otherwise the guest cart is deleted
    once its lines are merged, and its language and country hint (the visitor's current ones)
    replace the user cart's.

    Returns None, changing nothing, when the guest cart is gone or no longer a guest cart by
    the time it is locked: a concurrent sign-in on the same session (a double-submitted form)
    merged it first.
    """
    if guest.user_id is not None or not guest.session_key:
        raise ValueError("Only a guest cart can be merged into a user's cart")
    with transaction.atomic():
        # Lock both carts in one statement, in pk order, so concurrent merges cannot deadlock;
        # then check again what the rows are now that nobody else can change them.
        locked = list(
            Cart.objects.select_for_update().filter(Q(pk=guest.pk) | Q(user=user)).order_by("pk")
        )
        current = next((cart for cart in locked if cart.pk == guest.pk), None)
        if current is None or current.user_id is not None or not current.session_key:
            return None
        guest = current
        target = next((cart for cart in locked if cart.pk != guest.pk), None)
        guest_lines = list(guest.lines.select_related(_LINE_VENDOR_ACCOUNT, "variant"))
        target_lines = (
            [] if target is None else list(target.lines.select_related("product", "variant"))
        )
        limits = {_key(line): _limit_or_zero(line) for line in guest_lines}
        plan = engine.merge_lines(
            [_state(line) for line in target_lines],
            [_state(line) for line in guest_lines],
            limits,
        )
        if target is None:
            outcome = _adopt(guest, user, guest_lines, plan)
        else:
            outcome = _merge_into(target, guest, target_lines, guest_lines, plan)
        changeset, apply = outcome
        if not dry_run:
            apply()
        # On a dry run the cart shows the planned values, unsaved.
        cart = target if target is not None else guest
        return CartMerge(cart=cart, changeset=changeset, adjusted=[m for m in plan if m.adjusted])


type Apply = Callable[[], None]  # applies a planned merge


def _adopt(
    guest: Cart, user: User, lines: list[CartLine], plan: list[engine.MergedLine]
) -> tuple[ChangeSet, Apply]:
    """The user has no cart: the guest cart becomes theirs, its lines capped or dropped."""
    changeset = ChangeSet()
    before = _cart_snapshot(guest)
    guest.user, guest.session_key = user, ""
    changeset.update(CART_MODEL, str(guest.public_id), before, _cart_snapshot(guest))
    by_key = {_key(line): line for line in lines}
    updates, deletes = _line_changes(changeset, by_key, plan)

    def apply() -> None:
        guest.save(update_fields=["user", "session_key", "updated_at"])
        for line in deletes:
            line.delete()
        for line in updates:
            line.save(update_fields=["quantity", "added_price_net", "updated_at"])

    return changeset, apply


def _merge_into(
    target: Cart,
    guest: Cart,
    target_lines: list[CartLine],
    guest_lines: list[CartLine],
    plan: list[engine.MergedLine],
) -> tuple[ChangeSet, Apply]:
    """Merge the guest lines into the user's cart, then delete the guest cart."""
    changeset = ChangeSet()
    before = _cart_snapshot(target)
    if guest.language:
        target.language = guest.language
    if guest.country_hint:
        target.country_hint = guest.country_hint
    changeset.update(CART_MODEL, str(target.public_id), before, _cart_snapshot(target))

    existing = {_key(line): line for line in target_lines}
    updates, deletes = _line_changes(changeset, existing, plan)
    guest_by_key = {_key(line): line for line in guest_lines}
    creates = []
    for merged in plan:
        if merged.key in existing or merged.quantity == 0:
            continue
        source = guest_by_key[merged.key]
        line = CartLine(
            cart=target,
            product_id=source.product_id,
            variant_id=source.variant_id,
            quantity=merged.quantity,
            added_price_net=merged.added_price_net,
        )
        changeset.create(LINE_MODEL, str(line.public_id), _line_snapshot(line))
        creates.append(line)
    changeset.delete(CART_MODEL, str(guest.public_id), _cart_snapshot(guest))

    def apply() -> None:
        guest.delete()  # its lines go with it, before the moved ones are created
        for line in deletes:
            line.delete()
        for line in updates:
            line.save(update_fields=["quantity", "added_price_net", "updated_at"])
        CartLine.objects.bulk_create(creates)
        target.save(update_fields=["language", "country_hint", "updated_at"])

    return changeset, apply


def _line_changes(
    changeset: ChangeSet, lines: dict[engine.LineKey, CartLine], plan: list[engine.MergedLine]
) -> tuple[list[CartLine], list[CartLine]]:
    """Plan the updates and deletions of the `lines` that the merge touches."""
    updates, deletes = [], []
    for merged in plan:
        line = lines.get(merged.key)
        if line is None:
            continue
        before = _line_snapshot(line)
        if merged.quantity == 0:
            changeset.delete(LINE_MODEL, str(line.public_id), before)
            deletes.append(line)
            continue
        line.quantity, line.added_price_net = merged.quantity, merged.added_price_net
        changeset.update(LINE_MODEL, str(line.public_id), before, _line_snapshot(line))
        updates.append(line)
    return updates, deletes


# --- Packages per vendor


def vendor_packages(cart: Cart) -> list[engine.VendorPackage[CartLine]]:
    """The cart's lines grouped by vendor, with current display prices and goods totals.

    This is the per-vendor split that shipping, tax and the order build on (SHP.4, ORD.3).
    """
    lines = cart.lines.select_related(_LINE_VENDOR_ACCOUNT, "variant").order_by("created_at", "id")
    return engine.group_by_vendor(
        engine.PricedLine(
            item=line,
            vendor_id=line.product.vendor_id,
            quantity=line.quantity,
            unit_price_net=_unit_price(line.product, line.variant),
            added_price_net=line.added_price_net,
        )
        for line in lines
    )


# --- The daily shipping health report (SHP.8) ----------------------------------------------------

HEALTH_REPORT_EMAIL_TEMPLATE: Final = "shipping.health_report"


def published_products_without_weight() -> list[ProductRef]:
    """Published products of active vendors that shipping cannot rate for want of a weight (see
    `engine.weight_missing`: variant override, else product weight). Read here because `shipping`
    never imports the catalog. Products of vendors that are not active are not shopped anyway."""
    products = list(
        Product.objects.filter(
            status=Product.Status.PUBLISHED, vendor__status=Vendor.Status.ACTIVE
        ).values_list("pk", "sku", "vendor__display_name", "weight_kg")
    )
    overrides: dict[int, list[Decimal | None]] = {}
    for product_id, override in Variant.objects.filter(
        product_id__in=[pk for pk, *_ in products]
    ).values_list("product_id", "weight_kg_override"):
        overrides.setdefault(product_id, []).append(override)
    return [
        ProductRef(pk=pk, sku=sku, vendor_name=name)
        for pk, sku, name, weight in products
        if engine.weight_missing(weight, overrides.get(pk, []))
    ]


def send_shipping_health_report(*, now: dt.datetime | None = None) -> HealthReport:
    """Run the seven shipping checks and email the report to the staff alert address (the ops
    alert address of ARC.16, else the operator's support address): one email per business day,
    and only when a check finds something. Nothing is changed in the shipping configuration."""
    moment = now or timezone.now()
    report = run_health_check(published_products_without_weight())
    for finding in report.findings:
        logger.warning("shipping health: %s %s", finding.check, finding.ref)
    if report.ok:
        return report  # owner choice: a clean day sends nothing (flip here to send it daily)
    recipient = alert_address()
    if not recipient:
        logger.warning("shipping health report ready and no alert email address is configured")
        return report
    day = moment.astimezone(business_tz()).date().isoformat()
    enqueue_email(
        recipient=recipient,
        template_key=HEALTH_REPORT_EMAIL_TEMPLATE,
        language=settings.LANGUAGE_CODE,
        context=engine.health_email_context(report),
        idempotency_key=f"shipping:health_report:{day}",
    )
    return report

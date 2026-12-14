"""SHP.7: the staff cart simulator page (`/_shipping/simulate/`).

Platform staff type a virtual cart (product and variant `public_id`, quantity) and a destination;
the page shows what the checkout would show: per-vendor lines, shipping options, VAT and totals,
and the blocking messages. It reads only: `simulate_cart` saves nothing (see `simulator`).
"""

import uuid
from decimal import Decimal
from typing import Any

from django import forms
from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.formats import number_format
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.cart.engine import MAX_LINE_QUANTITY
from apps.core.public_forms import not_anonymous
from apps.vendors.models import Vendor
from apps.vendors.scoping import is_platform_staff

from . import engine
from .simulator import InvalidQuantity, SimulatedLine, UnknownItem, simulate_cart
from .ui.present import block_message, cart_blocks, money

MAX_LINES = 30


class QuantityRange(ValueError):
    """A quantity outside 1..MAX_LINE_QUANTITY; its message is already worded for staff."""


STATE_LABELS = {
    engine.READY: _("Ready"),
    engine.QUOTE: _("Quote needed"),
    engine.BLOCKED: _("Blocked"),
}


def rate_text(rate: Decimal | None) -> str:
    """A VAT rate without trailing zeros: `22%`, `0%`, `7.7%`."""
    if rate is None:
        return ""
    plain = Decimal(format(rate.normalize(), "f"))
    return f"{number_format(plain, use_l10n=True)}%"


def unit_price_text(amount: Decimal, rate: Decimal | None) -> str:
    """A line's net unit price, or a dash when the checkout priced nothing (zero price and no VAT
    decision: an on-request or not-for-sale item), so a blocked line never reads as a free one. A
    priced line whose package waits for a quote keeps its price."""
    if rate is None and not amount:
        return "\u2014"
    return money(amount)


def package_view(vendor_name: str, package: engine.PackageSummary) -> dict[str, Any]:
    """One vendor's package as the template shows it. Its messages are shown under the vendor
    only, with the checkout's wording, never twice."""
    totals = package.totals
    messages: list[tuple[str, str]] = []
    for block in package.blocks:
        entry = (block.code, block_message(block))
        if entry not in messages:
            messages.append(entry)
    return {
        "vendor": vendor_name,
        "state": package.state,
        "state_label": STATE_LABELS.get(package.state, package.state),
        "lines": [
            {
                "title": line.title,
                "quantity": line.quantity,
                "unit_price": unit_price_text(line.unit_price_net, line.tax_rate),
                "rate": rate_text(line.tax_rate),
            }
            for line in package.lines
        ],
        "options": [
            {
                "label": option.label,
                "price": money(option.net),
                "min_days": option.min_days,
                "max_days": option.max_days,
                "selected": option.key == package.selected_shipping,
            }
            for option in package.shipping_options
        ],
        "messages": messages,
        "totals": (
            {
                "goods_net": money(totals.goods_net),
                "shipping_net": money(totals.shipping_net),
                "tax_total": money(totals.tax_total),
                "grand_total": money(totals.grand_total),
            }
            if totals is not None
            else None
        ),
    }


def parse_lines(text: str) -> list[SimulatedLine]:
    """One line per cart line: `<product public_id> <quantity> [<variant public_id>]`.

    Commas count as spaces; blank lines are skipped. A bad id or quantity raises `ValueError`
    naming the line."""
    lines: list[SimulatedLine] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        parts = raw.replace(",", " ").split()
        if not parts:
            continue
        try:
            if len(parts) not in (2, 3):
                raise ValueError
            quantity = int(parts[1])
            if not 1 <= quantity <= MAX_LINE_QUANTITY:
                raise QuantityRange(
                    _("Line %(number)d: the quantity must be 1 to %(max)d.")
                    % {"number": number, "max": MAX_LINE_QUANTITY}
                )
            lines.append(
                SimulatedLine(
                    product=uuid.UUID(parts[0]),
                    quantity=quantity,
                    variant=uuid.UUID(parts[2]) if len(parts) == 3 else None,
                )
            )
        except QuantityRange:
            raise
        except ValueError:
            raise ValueError(
                _("Line %(number)d: expected a product id, a quantity and optionally a variant id.")
                % {"number": number}
            ) from None
    if len(lines) > MAX_LINES:
        raise ValueError(_("At most %(max)d lines.") % {"max": MAX_LINES})
    return lines


class SimulatorForm(forms.Form):
    lines = forms.CharField(
        label=_("Cart lines"),
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text=_(
            "One per line: product id, quantity, and optionally a variant id. "
            "Draft and archived products can be simulated too."
        ),
    )
    country = forms.CharField(label=_("Country"), min_length=2, max_length=2)
    postcode = forms.CharField(label=_("Postcode"), required=False, max_length=16)
    city = forms.CharField(label=_("City"), required=False, max_length=100)
    quotes_enabled = forms.BooleanField(label=_("Quotes enabled"), required=False, initial=True)

    def clean_country(self) -> str:
        return str(self.cleaned_data["country"]).strip().upper()

    def clean_lines(self) -> list[SimulatedLine]:
        try:
            lines = parse_lines(self.cleaned_data["lines"])
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from None
        if not lines:
            raise forms.ValidationError(_("Add at least one line."))
        return lines


@not_anonymous(
    reason="a visitor is sent to the sign-in page; anyone who is not platform staff gets 404",
    purpose="Simulate a virtual cart through the checkout",
    task="SHP.7",
)
@never_cache
@require_http_methods(["GET", "POST"])
def simulator_page(request: HttpRequest) -> HttpResponse:
    """`/_shipping/simulate/`: a visitor is sent to the sign-in page; anyone who is not platform
    staff gets 404. Nothing is saved: a POST only previews."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), login_url=settings.MFA_LOGIN_URL)
    if not is_platform_staff(request.user):
        raise Http404
    context: dict[str, Any] = {}
    if request.method == "POST":
        form = SimulatorForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            address = {
                "line1": "Simulated address",
                "city": data["city"],
                "postcode": data["postcode"],
                "country": data["country"],
            }
            try:
                preview = simulate_cart(
                    data["lines"],
                    address,
                    language=getattr(request, "LANGUAGE_CODE", "en"),
                    quotes_enabled=data["quotes_enabled"],
                )
            except InvalidQuantity:
                form.add_error(
                    "lines",
                    _("The quantity of one item must be 1 to %(max)d, summing repeated lines.")
                    % {"max": MAX_LINE_QUANTITY},
                )
            except UnknownItem as exc:
                form.add_error("lines", str(exc))
            else:
                vendor_ids = [p.vendor_id for p in preview.packages]
                names = dict(
                    Vendor.objects.filter(pk__in=vendor_ids).values_list("pk", "display_name")
                )
                context["preview"] = preview
                context["grand_total"] = money(preview.totals.grand_total) if preview.totals else ""
                context["cart_messages"] = cart_blocks(preview)
                context["packages"] = [
                    package_view(names.get(p.vendor_id, str(p.vendor_id)), p)
                    for p in preview.packages
                ]
    else:
        form = SimulatorForm()
    context["form"] = form
    response = render(request, "orders/staff/simulator.html", context)
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response

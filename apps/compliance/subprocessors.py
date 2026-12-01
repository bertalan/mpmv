"""The sub-processor register (CMP.4, spec 11 "Record of processing activities").

A reviewed data file, not a table: adding a provider is a code change that goes through review
and appears on the public page at `privacy/sub-processors/`. Entries name the kind of service and
the data it receives; the operator's DPA and the transfer safeguard are what the privacy policy
(CMP.31) refers to. Product names are limited to what the spec itself names.
"""

from dataclasses import dataclass

from django.conf import settings
from django.utils.translation import gettext_noop as _


@dataclass(frozen=True)
class SubProcessor:
    key: str
    category: str
    name: str
    purpose: str
    data: str
    location: str
    safeguard: str
    public: bool = True
    # False for a provider the vendor chooses and contracts itself: it is not our sub-processor
    # (art. 28(4) GDPR) and the page lists it in a second table with its own lead.
    sub_processor: bool = True
    # The `INGEST_ENRICHER` value that enables a platform AI provider; "" for every other entry.
    # A platform AI provider is listed only while the operator has it enabled (F7).
    enabled_by: str = ""
    # False while the location and safeguard of the entry are unconfirmed by the owner or counsel.
    verified: bool = True


REGISTER: tuple[SubProcessor, ...] = (
    SubProcessor(
        "payments",
        "payments",
        "Stripe",
        _("Card and wallet payments, payouts to vendors"),
        _("Payment references, amount, country, billing name and email"),
        _("EU and USA"),
        _("DPA and standard contractual clauses"),
    ),
    SubProcessor(
        "carriers",
        "carriers",
        _("Shipping carriers"),
        _("Delivery of the parcels the vendors send"),
        _("Recipient name, delivery address, phone number and email"),
        _("EU"),
        _("DPA of each carrier"),
    ),
    SubProcessor(
        "email",
        "email",
        _("Transactional email provider"),
        _("Order and account emails"),
        _("Email address, name and the content of the message"),
        _("EU"),
        _("DPA"),
    ),
    SubProcessor(
        "ai_gemini",
        "ai",
        "Gemini (Google)",
        _("Drafts of translations and product texts reviewed by staff"),
        _("Catalogue and page texts; no customer account data"),
        _("EU and USA"),
        _("DPA and standard contractual clauses"),
        enabled_by="gemini",
        verified=False,  # PENDING owner/counsel verification of location and safeguard
    ),
    SubProcessor(
        "ai_claude",
        "ai",
        "Claude (Anthropic)",
        _("Drafts of translations and product texts reviewed by staff"),
        _("Catalogue and page texts; no customer account data"),
        _("USA"),
        _("DPA and standard contractual clauses"),
        enabled_by="claude",
        verified=False,  # PENDING owner/counsel verification of location and safeguard
    ),
    SubProcessor(
        "ai_openai",
        "ai",
        "OpenAI",
        _("Drafts of translations and product texts reviewed by staff"),
        _("Catalogue and page texts; no customer account data"),
        _("USA"),
        _("DPA and standard contractual clauses"),
        enabled_by="openai",
        verified=False,  # PENDING owner/counsel verification of location and safeguard
    ),
    SubProcessor(
        "ai_vendor",
        "ai",
        _("AI provider chosen directly by the vendor (not a sub-processor of the platform)"),
        _(
            "Draft product texts and draft translations of that vendor's events, "
            "reviewed before publication"
        ),
        _("Product data and event texts only; no customer data; no contact fields"),
        _("EU and USA"),
        _(
            "The vendor is the controller and the provider acts for the vendor under its own "
            "contract. The platform only routes the calls and keeps the vendor's key, encrypted, "
            "as the vendor's processor"
        ),
        sub_processor=False,
        verified=False,  # PENDING owner/counsel verification of the location
    ),
    SubProcessor(
        "hosting",
        "hosting",
        _("Hosting provider"),
        _("Servers, database, file storage and backups"),
        _("All data the platform holds, encrypted at rest"),
        _("EU"),
        _("DPA"),
    ),
    SubProcessor(
        "geocoding",
        "geocoding",
        _("Geocoding provider"),
        _("Coordinates of event places entered by editors"),
        _("Place address text; no customer data"),
        _("EU"),
        _("Public data only"),
    ),
    SubProcessor(
        "map_tiles",
        "map_tiles",
        _("Map tile provider"),
        _("Map images shown on event pages"),
        _("The visitor's IP address and the tiles requested"),
        _("EU"),
        _("Tiles are proxied through the platform; no cookies"),
    ),
)


def public_register() -> tuple[SubProcessor, ...]:
    """Every entry the page shows: the operator's enabled AI provider only, not the others."""
    enabled = settings.INGEST_ENRICHER
    return tuple(
        entry
        for entry in REGISTER
        if entry.public and (not entry.enabled_by or entry.enabled_by == enabled)
    )


def our_sub_processors() -> tuple[SubProcessor, ...]:
    return tuple(entry for entry in public_register() if entry.sub_processor)


def vendor_chosen() -> tuple[SubProcessor, ...]:
    return tuple(entry for entry in public_register() if not entry.sub_processor)

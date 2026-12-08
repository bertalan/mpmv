"""Feed pairs: read, propose and change them (SEO.20, spec 10; ARC.24 flow).

`set_feed_pairs` is the only writer of `FeedPair`. It returns a `ChangeSet` (dry-run shows the
diff and writes nothing), refuses a confirmation without a recent second factor, and a change
is a new version of the pair with the previous one closed, one AuditLog entry per row.
Shipping destinations come from `apps.shipping.services` (shipping never imports seo).

SEO.24: enabling a pair creates its Merchant API data source (after the pair is written; a
failure is logged and `merchant_sync.sync_pair` retries it), disabling one deletes its items and
data source at the end of the same transaction (a failure refuses the change) and needs
`confirm_removal=True` when it holds items. The dry-run shows both, with the item count.
"""

import logging
from collections.abc import Iterable

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.countries import EU_MEMBER_STATES, OFFICIAL_LANGUAGES
from apps.core.language_checks import is_language_gated
from apps.core.language_services import current_language_codes
from apps.core.services import run_mutation
from apps.shipping import services as shipping

from . import feed_pair_engine as engine
from . import merchant_sources
from .feed_pair_engine import PairSpec, StepUpRequired
from .merchant_client import MerchantClient, MerchantError, get_merchant_client
from .models import FeedPair

logger = logging.getLogger(__name__)

FEED_PAIRS_CHANGED = "seo.feed_pairs.configured"
MODEL = "seo.feedpair"

__all__ = [
    "FEED_PAIRS_CHANGED",
    "PairSpec",
    "RemovalNotConfirmed",
    "StepUpRequired",
    "current_specs",
    "feed_pairs",
    "missing_proposals",
    "proposed_pairs",
    "set_feed_pairs",
]


class RemovalNotConfirmed(Exception):
    """Disabling pairs that hold Merchant items needs the confirmation of the removal.
    `counts` maps the pair key ("IT-it") to its item count (`None` when Google could not be
    asked). A pair whose data source is empty needs no confirmation."""

    def __init__(self, counts: dict[str, int | None]) -> None:
        self.counts = counts
        super().__init__(
            _("Disabling these pairs deletes their items from Google: %(pairs)s.")
            % {"pairs": ", ".join(sorted(counts))}
        )


def current_pairs() -> list[FeedPair]:
    """The open-ended (current) row of every pair, enabled or not."""
    return list(FeedPair.objects.filter(valid_to__isnull=True))


def feed_pairs() -> list[FeedPair]:
    """The enabled (target country, language) pairs."""
    return [pair for pair in current_pairs() if pair.enabled]


def current_specs() -> dict[tuple[str, str], PairSpec]:
    return {
        (p.country, p.language): PairSpec(p.country, p.language, p.enabled) for p in current_pairs()
    }


def _languages() -> tuple[list[str], list[str]]:
    site = current_language_codes()
    return site, [code for code in site if is_language_gated(code)]


def proposed_pairs() -> list[PairSpec]:
    """The default pairs for the countries an active vendor ships to (EU only, D-59)."""
    site, gated = _languages()
    destinations = shipping.destination_countries(EU_MEMBER_STATES)
    return engine.propose(
        destinations, site_languages=site, gated=gated, official=OFFICIAL_LANGUAGES
    )


def missing_proposals() -> list[PairSpec]:
    """Proposed pairs staff have not decided on yet: a pair that exists keeps staff's choice."""
    known = current_specs()
    return [spec for spec in proposed_pairs() if (spec.country, spec.language) not in known]


def refusal_message(refusal: engine.Refusal) -> str:
    """The staff-facing text of a refusal (formal register)."""
    params = {"country": refusal.country, "language": refusal.language}
    match refusal.code:
        case engine.NOT_EU:
            return (
                _("%(country)s is not an EU country: feed pairs are limited to EU countries.")
                % params
            )
        case engine.UNKNOWN_LANGUAGE:
            return _("The language %(language)s is not a language of this site.") % params
        case _:
            return (
                _(
                    "The language %(language)s cannot be turned on: "
                    "its translations have not been reviewed yet."
                )
                % params
            )


def _snapshot(spec: PairSpec) -> dict[str, object]:
    return {"country": spec.country, "language": spec.language, "enabled": spec.enabled}


def set_feed_pairs(
    wanted: Iterable[PairSpec],
    *,
    ctx: AuditContext,
    stepped_up: bool,
    dry_run: bool = False,
    confirm_removal: bool = False,
    client: MerchantClient | None = None,
) -> ChangeSet:
    """Make each pair of `wanted` as given: new pairs are added, a changed switch is a new
    version. Pairs not mentioned stay as they are.

    Refused with `ValidationError` for a non-EU country, a language the site does not serve, or
    a gated language turned on (nothing is written), and with `StepUpRequired` for a
    confirmation (not a dry-run) without a recent second factor, and with `RemovalNotConfirmed`
    when a disabled pair holds Merchant items and `confirm_removal` is not set.
    """
    site, gated = _languages()
    specs = list({(s.country, s.language): s for s in wanted}.values())
    found = [r for spec in specs for r in engine.refusals(spec, site_languages=site, gated=gated)]
    if found:
        raise ValidationError([ValidationError(refusal_message(r), code=r.code) for r in found])
    if not dry_run and not stepped_up:
        raise StepUpRequired(
            _(
                "To change the feed pairs, please confirm your identity with your "
                "second factor again."
            )
        )

    now = timezone.now()
    open_rows = {(p.country, p.language): p for p in current_pairs()}
    changes = ChangeSet()
    closing: list[FeedPair] = []
    adding: list[PairSpec] = []
    disabling: list[PairSpec] = []
    for spec in sorted(specs):
        row = open_rows.get((spec.country, spec.language))
        if row is None:
            changes.create(MODEL, spec.key, _snapshot(spec))
        elif row.enabled != spec.enabled:
            old = PairSpec(row.country, row.language, row.enabled)
            changes.update(MODEL, spec.key, {"valid_to": None}, {"valid_to": now})
            changes.create(MODEL, spec.key, _snapshot(spec), supersedes=_snapshot(old))
            closing.append(row)
            if not spec.enabled:
                disabling.append(spec)
        else:
            continue
        adding.append(spec)

    enabling = [s for s in adding if s.enabled]
    remote = client or get_merchant_client()  # building it makes no request
    counts: dict[str, int | None] = {}
    for spec in disabling:
        if merchant_sources.data_source(spec.country, spec.language) is not None:
            counts[spec.key] = merchant_sources.item_count(spec.country, spec.language, remote)
    if dry_run:
        for key, count in counts.items():
            changes.delete(merchant_sources.MODEL, key, {"items": count})
        for spec in enabling:
            changes.create(merchant_sources.MODEL, spec.key, {"data_source": "to be created"})
    elif any(n != 0 for n in counts.values()) and not confirm_removal:
        raise RemovalNotConfirmed({k: n for k, n in counts.items() if n != 0})

    def apply() -> None:
        for row in closing:
            row.valid_to = now
            row.save(update_fields=["valid_to", "updated_at"])
        FeedPair.objects.bulk_create(
            [
                FeedPair(country=s.country, language=s.language, enabled=s.enabled, valid_from=now)
                for s in adding
            ]
        )

    with transaction.atomic():
        result = run_mutation(changes, apply, ctx=ctx, action=FEED_PAIRS_CHANGED, dry_run=dry_run)
        # The irreversible remote delete comes last, inside the transaction: a failed local write
        # never reaches Google, and a failed remote call rolls the pair change back (refusal).
        if not dry_run:
            for spec in disabling:
                merchant_sources.delete_data_source(spec.country, spec.language, remote, ctx=ctx)
    if not dry_run:
        for spec in enabling:
            try:
                merchant_sources.ensure_data_source(spec.country, spec.language, remote, ctx=ctx)
            except MerchantError:
                logger.warning("Merchant data source not created for %s", spec.key)
    return result

"""`manage.py resolve_stale_reversal`: settle a stale transfer reversal by hand (PAY.9).

A Finance and payments member checks the provider dashboard first, then records what it shows:
`reversed --ref <reversal reference>` finishes the refund without calling the provider;
`not_reversed` re-arms the retry under a new provider key, so the next sweep calls it once.
The session action `stale_reversal_resolve` is critical (D-32, on the floor), but a command runs
with shell access on the server, outside any browser session: as for `bootstrap_platform_owner`,
the control is who may open a shell on the deployment, and the audit entry records the route as
`step_up: server_shell`. The named member is the audited actor and must hold the role. Both
outcomes are checked against the provider's own list of the transfer's reversals first.
"""

import uuid
from typing import Any

from django.core.exceptions import PermissionDenied
from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.accounts.models import User
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.ledger import refunds
from apps.ledger.models import Refund


class Command(BaseCommand):
    help = (
        "Resolve a transfer reversal left in flight past the provider's key window, after "
        "checking the provider dashboard."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("refund", help="The refund's public id (from the stale alert).")
        parser.add_argument("outcome", choices=refunds.STALE_OUTCOMES)
        parser.add_argument("--ref", default="", help="The reversal reference (reversed only).")
        parser.add_argument("--actor", required=True, help="Email of the Finance member.")
        parser.add_argument(
            "--reason", required=True, help="What the provider dashboard shows (audited hashed)."
        )
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args: Any, **options: Any) -> None:
        try:
            refund_id = uuid.UUID(options["refund"])
        except ValueError as exc:
            raise CommandError("The refund is its public id (a UUID).") from exc
        actor = User.objects.filter(email__iexact=options["actor"]).first()
        refund = Refund.objects.filter(public_id=refund_id).first()
        if actor is None or refund is None:
            raise CommandError("Unknown actor or refund.")
        ctx = AuditContext(
            actor_id=actor.pk,
            actor_label=f"staff:{actor.public_id}",
            source=AuditLog.Source.COMMAND,
        )
        try:
            changes = refunds.resolve_stale_reversal(
                refund,
                options["outcome"],
                actor=actor,
                step_up=refunds.StepUp.SERVER_SHELL,
                ctx=ctx,
                reason=options["reason"],
                provider_ref=options["ref"],
                dry_run=options["dry_run"],
            )
        except (PermissionDenied, refunds.RefundRefused) as exc:
            raise CommandError(str(exc)) from exc
        verb = "would resolve" if options["dry_run"] else "resolved"
        for change in changes.changes:
            self.stdout.write(f"{verb} {change.key}: {options['outcome']}")

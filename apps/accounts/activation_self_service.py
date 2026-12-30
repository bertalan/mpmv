"""Self-service activation (CORE.19, 2/4, spec 02 "Account activation").

A not-yet-activated account (migrated or imported, no usable password) asks for its activation
link on the activation page, through "forgot password" or by a failed sign-in, and gets a CORE.15
link at once, no batch and no approval. The link is a session-free action link of the purpose
`activation.PURPOSE`: the server keeps single use (`ActionLinkUse`), expiry
(`ACTION_LINK_MAX_AGE`) and the audit; a newer link or any password change revokes the older
ones. Setting the password never signs anyone in: the holder goes to the sign-in page, and a
vendor member enrols MFA there (CORE.4).

- No enumeration: `request_activation` seals the address and queues one job and nothing else,
  so the request path is identical for every address. The job does the account-specific work and
  writes exactly one `REQUESTED` row (a real account by public id, else `unknown`; the typed
  address is never stored).
- At most `ACTIVATION_EMAIL_LIMIT` links per typed address an hour (a real and an unknown address
  are limited alike) and `ACTIVATION_IP_LIMIT` requests per IP in 15 minutes; a limited request
  gets the same neutral answer (the IP limit answers 429 on the request page, like the reset).
- A privileged account (staff, superuser, a group or a permission) never gets a link.

The token is a credential: it is never logged or audited.
"""

import datetime as dt
from dataclasses import replace

from django.conf import settings
from django.db import transaction

from apps.core.audit import AuditContext, record
from apps.core.encryption import configured_keyring
from apps.core.models import AuditLog
from apps.core.privacy import keyed_hash
from apps.core.services import consume_rate_limit
from apps.core.tasks import enqueue
from apps.core.throttling import ip_bucket

from . import activation, engine, tasks
from .models import User, normalize_email_address
from .services import (
    UNKNOWN_ACCOUNT,
    USER_MODEL,
    ActionLinkCheck,
    ActionLinkSpent,
    audit_refused_action_link,
    check_action_token,
    complete_password_reset,
    login_retry_after,
    send_action_link_email,
    spend_session_free_link,
)

REQUESTED = "accounts.activation.requested"
COMPLETED = "accounts.activation.completed"
JOB = "accounts.send_activation_link"
JOB_CONTEXT = "accounts.activation.request"  # the sealed address in the job arguments
EMAIL_AUDIT_PURPOSE = "activation-address"
RATE_WINDOW = dt.timedelta(minutes=15)
EMAIL_WINDOW = dt.timedelta(hours=1)
_EMAIL_MAX = 254


class InvalidActivationLink(Exception):
    """The link is expired, used, revoked, malformed or names nobody: one answer for all."""


def ip_wait(scope: str, ip: str | None) -> dt.timedelta:
    """The longer of the sign-in IP lockout and this step's own per-IP window; zero when allowed.

    The IP lockout (CORE.5) is read first and counts nothing, so a locked-out IP cannot use
    these pages to keep guessing; the own window counts one use only when it passes.
    """
    locked = login_retry_after(None, ip)
    if locked:
        return locked
    return consume_rate_limit(
        f"activation:{scope}:ip:{ip_bucket(ip) or 'unknown'}",
        limit=settings.ACTIVATION_IP_LIMIT,
        window=RATE_WINDOW,
    )


def request_activation(email: str, *, ip: str | None) -> None:
    """Queue the work for a request and answer nothing, for every address alike."""
    normalized = normalize_email_address(email)[:_EMAIL_MAX]
    sealed = configured_keyring().encrypt(normalized, context=JOB_CONTEXT)
    enqueue(tasks.send_activation_link, sealed_address=sealed, ip=ip)


def _address_limited(address: str) -> bool:
    """Count one link for `address` against the hourly limit; True when it is over it."""
    return bool(
        consume_rate_limit(
            f"activation:email:{keyed_hash(address, purpose=EMAIL_AUDIT_PURPOSE)}",
            limit=settings.ACTIVATION_EMAIL_LIMIT,
            window=EMAIL_WINDOW,
        )
    )


def send_activation_link(user: User, *, ctx: AuditContext, counted: bool = False) -> bool:
    """Email `user` the activation link now (the account must be `awaiting_activation`).

    Every path (the activation page, "forgot password", a failed sign-in) goes through here, so
    all of them count against the same `ACTIVATION_EMAIL_LIMIT` an hour per address. A caller
    that already counted the typed address passes `counted=True`. Returns whether a link went out.
    """
    if not counted and _address_limited(user.email):
        return False
    send_action_link_email(
        purpose=activation.PURPOSE,
        object_key=str(user.public_id),
        version=activation.LINK_VERSION,
        template_key=activation.LINK_TEMPLATE,
        context={"reminder": False, "expires_hours": settings.ACTION_LINK_MAX_AGE // 3600},
        ctx=ctx,
        recipient=user,
    )
    return True


def deliver_activation_request(sealed_address: str, *, ip: str | None) -> None:
    """The job behind `request_activation`: email a link when the address is eligible.

    Exactly one `REQUESTED` row is written: it names the real account when there is one
    (`eligible` says whether a link went out) or `unknown`.
    """
    ctx = AuditContext(actor_label="anonymous", source=AuditLog.Source.SYSTEM, ip=ip)
    normalized = configured_keyring().decrypt(sealed_address, context=JOB_CONTEXT)
    allowed = bool(normalized) and not _address_limited(normalized)
    user = User.objects.filter(email=normalized, is_active=True).first() if allowed else None
    with transaction.atomic():
        if user is None:
            record(ctx, REQUESTED, USER_MODEL, UNKNOWN_ACCOUNT, None, None)
            return
        eligible = activation.awaiting_activation(user)
        record(ctx, REQUESTED, USER_MODEL, str(user.public_id), None, {"eligible": eligible})
        if eligible:
            send_activation_link(user, ctx=ctx, counted=True)


def _usable(token: str, now: float | None) -> ActionLinkCheck | None:
    check = check_action_token(token, now=now)
    if check.refusal is not None or check.user is None or check.claims is None:
        return None
    return check if check.claims.purpose == activation.PURPOSE else None


def _audit_refusal(
    token: str, ctx: AuditContext, now: float | None, fallback: str = engine.USED
) -> None:
    check = check_action_token(token, now=now)
    if check.claims is not None and check.claims.purpose == activation.PURPOSE:
        audit_refused_action_link(replace(check, refusal=check.refusal or fallback), ctx)


def resolve_link(token: str, *, now: float | None = None) -> User | None:
    """The user a usable link belongs to, or None. Read-only: safe for a GET."""
    check = _usable(token, now)
    return check.user if check else None


def complete_activation(
    token: str, new_password: str, *, ctx: AuditContext, now: float | None = None
) -> User:
    """Set the first password behind a usable link, once.

    Raises `InvalidActivationLink` for any bad link and Django's `ValidationError` for a refused
    password (nothing changes and the link stays usable). The user row is locked and the link
    checked again, so two parallel submissions cannot both succeed; the single use is spent in
    the same transaction as the password change. Every session of the user ends.
    """
    candidate = _usable(token, now)
    if candidate is None or candidate.user is None:
        _audit_refusal(token, ctx, now)
        raise InvalidActivationLink
    refused = False
    fallback = engine.USED
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=candidate.user.pk)
        check = _usable(token, now)
        if check is None or check.user is None or check.user.pk != user.pk:
            refused = True
        else:
            complete_password_reset(user, new_password, ctx=ctx)
            try:
                spend_session_free_link(check, ctx=ctx)
            except ActionLinkSpent as spent:
                transaction.set_rollback(True)
                refused = True
                fallback = str(spent) or engine.USED
            else:
                record(ctx, COMPLETED, USER_MODEL, str(user.public_id), None, None)
    if refused:
        _audit_refusal(token, ctx, now, fallback)
        raise InvalidActivationLink
    return user

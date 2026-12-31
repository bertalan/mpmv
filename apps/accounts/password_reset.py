"""Customer password reset (CORE.33, spec 02): the service behind the request and set pages.

The link is a CORE.15 secure action link of the session-free purpose `PURPOSE`: a signed token
bound to the user, the issue generation and the password stamp. The server keeps single use
(`ActionLinkUse`, a unique insert), expiry (`PASSWORD_RESET_TIMEOUT`) and the audit; a newer link
or any password change revokes the older ones. The Continue POST never honours it (no sign-in):
only this module's pages check it (`resolve_reset_link`) and spend it (`complete_reset`).

- No enumeration: `request_password_reset` seals the address, queues one job and returns
  nothing, whatever was typed, so the request path is identical for every address (same queries,
  no rendering). The job does everything account-specific. The per-address limit is silent too.
- Only an active, non-privileged account gets a link: staff, superusers and anyone holding a
  group or permission get nothing and the very same reply as an unknown address (their attempt
  is audited against the real account with `eligible: false`); they recover through their
  passkey or MFA path (the unlock rule, CORE.8). Eligibility is checked again when the link is
  checked and spent (`may_act`), so a promotion after the mail kills the link.
- `complete_reset` re-checks the link under a row lock, validates the password with the site
  validators (including the breached-password check, CORE.28) and calls
  `complete_password_reset`, which audits it, ends every session of the user (CORE.24) and clears
  the sign-in lockout.

The token is a credential: it is never logged or audited.
"""

import datetime as dt
import logging
from dataclasses import replace

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.audit import AuditContext, record
from apps.core.encryption import configured_keyring
from apps.core.models import AuditLog
from apps.core.privacy import keyed_hash
from apps.core.services import consume_rate_limit
from apps.core.tasks import enqueue
from apps.core.throttling import ip_bucket

from . import engine, tasks
from .activation import awaiting_activation
from .activation_self_service import send_activation_link
from .models import User, normalize_email_address
from .services import (
    UNKNOWN_ACCOUNT,
    USER_MODEL,
    ActionLinkCheck,
    ActionLinkSpent,
    ActionPurpose,
    audit_refused_action_link,
    check_action_token,
    complete_password_reset,
    is_privileged,
    login_retry_after,
    register_action_purpose,
    send_action_link_email,
    spend_session_free_link,
)

logger = logging.getLogger(__name__)

RESET_EMAIL_TEMPLATE = "accounts.password_reset"
RESET_REQUESTED = "accounts.password_reset.requested"
RESET_COMPLETED = "accounts.password_reset.completed"
PURPOSE = "accounts.password_reset"
LINK_VERSION = "1"  # the object has no version of its own; a password change revokes the link
# Where the emailed link opens (the reset views, 2/2): the token rides in the path.
RESET_LINK_PATH = "/account/password/reset/{token}/"
REQUEST_PATH = "/account/password/reset/"  # the request page: where a refused link leads
RATE_WINDOW = dt.timedelta(minutes=15)
EMAIL_WINDOW = dt.timedelta(hours=1)
_EMAIL_MAX = 254
JOB_CONTEXT = "accounts.password_reset.request"  # the sealed address in the job arguments
EMAIL_AUDIT_PURPOSE = "password-reset-address"


class InvalidResetLink(Exception):
    """The link is expired, used, revoked, malformed or names nobody: one answer for all."""


def reset_lifetime_seconds() -> int:
    return int(settings.PASSWORD_RESET_TIMEOUT)


def _eligible(user: User) -> bool:
    return user.is_active and not is_privileged(user)


def _version_of(object_key: str) -> str | None:
    try:
        user = User.objects.filter(public_id=object_key).first()
    except ValidationError:  # not a UUID
        return None
    return LINK_VERSION if user is not None and _eligible(user) else None


def register_reset_purpose() -> None:
    """Register the reset link with the CORE.15 action links (AppConfig.ready)."""
    register_action_purpose(
        ActionPurpose(
            name=PURPOSE,
            version_of=_version_of,
            url_of=lambda object_key: REQUEST_PATH,
            may_act=lambda object_key, user: _eligible(user),
            max_age=reset_lifetime_seconds(),
            session_free=True,
            link_path=lambda token: RESET_LINK_PATH.format(token=token),
        )
    )


def _usable(token: str, now: float | None) -> ActionLinkCheck | None:
    check = check_action_token(token, now=now)
    if check.refusal is not None or check.user is None or check.claims is None:
        return None
    return check if check.claims.purpose == PURPOSE else None


def _audit_refusal(
    token: str, ctx: AuditContext, now: float | None, fallback: str = engine.USED
) -> None:
    """Audit a refused link of this purpose against its account (expired, used, revoked, no
    longer eligible); anything else is only logged by the CORE.15 service. Never the token."""
    check = check_action_token(token, now=now)
    if check.claims is not None and check.claims.purpose == PURPOSE:
        # A rolled-back race loser re-reads a link that looks valid again: keep a reason.
        audit_refused_action_link(replace(check, refusal=check.refusal or fallback), ctx)


def resolve_reset_link(token: str, *, now: float | None = None) -> User | None:
    """The user a usable link belongs to, or None. Read-only: safe for a GET."""
    check = _usable(token, now)
    return check.user if check else None


def captcha_required() -> bool:
    """Whether the request page must pass the CORE.5 captcha, like the sign-in (the view calls
    `captcha.captcha_passes(request)` on the POST when this is true)."""
    return bool(settings.CAPTCHA_ENABLED)


def _ip_wait(scope: str, ip: str | None) -> dt.timedelta:
    """The longer of the sign-in IP lockout and this step's own per-IP window; zero when allowed.

    The sign-in IP lockout (CORE.5) applies, so a locked-out IP cannot use the reset pages to
    keep guessing. The account lockout does not: a reset is the way out of it (Q-18). The IP
    lockout is read first and counts nothing; the own window counts one use only when it passes.
    """
    locked = login_retry_after(None, ip)
    if locked:
        return locked
    return consume_rate_limit(
        f"password-reset:{scope}:ip:{ip_bucket(ip) or 'unknown'}",
        limit=settings.PASSWORD_RESET_IP_LIMIT,
        window=RATE_WINDOW,
    )


def request_retry_after(ip: str | None) -> dt.timedelta:
    """Count one reset request from `ip`; zero when allowed, else the wait (Retry-After)."""
    return _ip_wait("request", ip)


def confirm_retry_after(ip: str | None) -> dt.timedelta:
    """Count one set-password attempt from `ip`; zero when allowed, else the wait."""
    return _ip_wait("confirm", ip)


def request_password_reset(email: str, *, ip: str | None) -> None:
    """Queue the work for a reset request and answer nothing, for every address alike.

    The request path does the same database work whatever was typed (a customer, staff, an
    inactive or unknown address): it seals the address and queues one job, so the response time
    tells nothing. The job (`deliver_reset_request`) does the lookup, the per-address limit, the
    eligibility check, the link and the mail. The sealed address is encrypted in the job's
    arguments, never plain.
    """
    normalized = normalize_email_address(email)[:_EMAIL_MAX]
    sealed = configured_keyring().encrypt(normalized, context=JOB_CONTEXT)
    enqueue(tasks.send_password_reset, sealed_address=sealed, ip=ip)


def deliver_reset_request(sealed_address: str, *, ip: str | None) -> None:
    """The job behind `request_password_reset`: email a link when the address is eligible.

    The per-address limit (`PASSWORD_RESET_EMAIL_LIMIT` an hour) is keyed on the typed address,
    so a real and an unknown address are limited alike and a victim's inbox cannot be flooded.
    Exactly one `RESET_REQUESTED` row is written. It names the real account when there is one
    (`eligible` says whether a link went out: a staff address gets none, and the attempt stays
    visible to staff), else `unknown`. The typed address is never stored.
    """
    ctx = AuditContext(actor_label="anonymous", source=AuditLog.Source.SYSTEM, ip=ip)
    normalized = configured_keyring().decrypt(sealed_address, context=JOB_CONTEXT)
    allowed = not normalized or not consume_rate_limit(
        f"password-reset:email:{keyed_hash(normalized, purpose=EMAIL_AUDIT_PURPOSE)}",
        limit=settings.PASSWORD_RESET_EMAIL_LIMIT,
        window=EMAIL_WINDOW,
    )
    user = (
        User.objects.filter(email=normalized, is_active=True).first()
        if normalized and allowed
        else None
    )
    eligible = user is not None and _eligible(user)
    with transaction.atomic():
        if user is None:
            record(ctx, RESET_REQUESTED, USER_MODEL, UNKNOWN_ACCOUNT, None, None)
            return
        activation = eligible and awaiting_activation(user)
        sent = True
        if activation:
            # CORE.19: "forgot password" of a non-activated account sends the activation link,
            # under the shared 3-an-hour limit; a throttled request is recorded as not sent.
            sent = send_activation_link(user, ctx=ctx)
        record(
            ctx,
            RESET_REQUESTED,
            USER_MODEL,
            str(user.public_id),
            None,
            {"eligible": eligible and sent},
        )
        if eligible and not activation:
            send_action_link_email(
                purpose=PURPOSE,
                object_key=str(user.public_id),
                version=LINK_VERSION,
                template_key=RESET_EMAIL_TEMPLATE,
                expires_in=reset_lifetime_seconds(),
                context={"expires_minutes": reset_lifetime_seconds() // 60},
                ctx=ctx,
                recipient=user,
            )


def complete_reset(
    token: str, new_password: str, *, ctx: AuditContext, now: float | None = None
) -> User:
    """Set the new password behind a usable link, once.

    Raises `InvalidResetLink` for any bad link and Django's `ValidationError` for a refused
    password (nothing changes and the link stays usable). The user row is locked and the link
    checked again, so two parallel submissions cannot both succeed; the single use is spent in
    the same transaction as the password change.
    """
    candidate = _usable(token, now)
    if candidate is None or candidate.user is None:
        _audit_refusal(token, ctx, now)
        raise InvalidResetLink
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
                transaction.set_rollback(True)  # undo the password change; audit outside
                refused = True
                fallback = str(spent) or engine.USED
            else:
                record(ctx, RESET_COMPLETED, USER_MODEL, str(user.public_id), None, None)
    if refused:
        # Outside the atomic block: an audit row written inside would roll back with it.
        _audit_refusal(token, ctx, now, fallback)
        raise InvalidResetLink
    return user

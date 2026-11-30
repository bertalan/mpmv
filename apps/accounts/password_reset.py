"""Customer password reset (CORE.33, spec 02): the service behind the request and set pages.

The link carries Django's `PasswordResetTokenGenerator` token plus the user's id. The token is
stateless: it hashes the user's id, password hash, last login and email with a timestamp, so it
expires (`settings.PASSWORD_RESET_TIMEOUT`), works once (setting the password changes the hash)
and dies with any other password change. Nothing about a link is stored.

- No enumeration: `request_password_reset` returns nothing, whether the address is known or not,
  and both paths write one audit row. The per-address limit is silent for the same reason.
- Only an active, non-privileged account gets a link: staff, superusers and anyone holding a
  group or permission reset through platform staff (the unlock rule, CORE.8).
- `complete_reset` re-checks the token under a row lock, validates the password with the site
  validators (including the breached-password check, CORE.28) and calls
  `complete_password_reset`, which audits it, ends every session of the user (CORE.24) and clears
  the sign-in lockout.

The token is a credential: it is never logged or audited, and `link_for` builds the URL so the
views own the route.
"""

import datetime as dt
import logging
from collections.abc import Callable

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.db import transaction
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.core.audit import AuditContext, record
from apps.core.privacy import keyed_hash
from apps.core.services import consume_rate_limit, enqueue_email
from apps.core.throttling import ip_bucket

from .models import User, normalize_email_address
from .services import UNKNOWN_ACCOUNT, USER_MODEL, complete_password_reset, is_privileged

logger = logging.getLogger(__name__)

RESET_EMAIL_TEMPLATE = "accounts.password_reset"
RESET_REQUESTED = "accounts.password_reset.requested"
RESET_COMPLETED = "accounts.password_reset.completed"
RESET_KEY_SALT = "mpmv.accounts.password-reset"
RATE_WINDOW = dt.timedelta(minutes=15)
EMAIL_WINDOW = dt.timedelta(hours=1)
_EMAIL_MAX = 254
_TOKEN_MAX_LENGTH = 200  # a real token is about 55 characters
_UID_MAX_LENGTH = 40
EMAIL_AUDIT_PURPOSE = "password-reset-address"


class InvalidResetLink(Exception):
    """The link is expired, used, revoked, malformed or names nobody: one answer for all."""


class ResetTokenGenerator(PasswordResetTokenGenerator):
    key_salt = RESET_KEY_SALT


_generator = ResetTokenGenerator()


def reset_lifetime_seconds() -> int:
    return int(settings.PASSWORD_RESET_TIMEOUT)


def reset_token_for(user: User) -> tuple[str, str]:
    """(uidb64, token) for `user`, valid until the lifetime ends or their password changes."""
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    return uidb64, _generator.make_token(user)


def _user_for(uidb64: str, token: str) -> User | None:
    if not (0 < len(uidb64) <= _UID_MAX_LENGTH and 0 < len(token) <= _TOKEN_MAX_LENGTH):
        return None
    try:
        pk = int(force_str(urlsafe_base64_decode(uidb64)))
    except (ValueError, TypeError, OverflowError, UnicodeDecodeError):
        return None
    user = User.objects.filter(pk=pk, is_active=True).first()
    if user is None or not _generator.check_token(user, token):
        return None
    return user


def resolve_reset_link(uidb64: str, token: str) -> User | None:
    """The user a usable link belongs to, or None. Read-only: safe for a GET."""
    return _user_for(uidb64, token)


def request_retry_after(ip: str | None) -> dt.timedelta:
    """Count one reset request from `ip`; zero when allowed, else the wait (Retry-After)."""
    return consume_rate_limit(
        f"password-reset:request:ip:{ip_bucket(ip) or 'unknown'}",
        limit=settings.PASSWORD_RESET_IP_LIMIT,
        window=RATE_WINDOW,
    )


def confirm_retry_after(ip: str | None) -> dt.timedelta:
    """Count one set-password attempt from `ip`; zero when allowed, else the wait."""
    return consume_rate_limit(
        f"password-reset:confirm:ip:{ip_bucket(ip) or 'unknown'}",
        limit=settings.PASSWORD_RESET_IP_LIMIT,
        window=RATE_WINDOW,
    )


def request_password_reset(
    email: str,
    *,
    ip: str | None,
    ctx: AuditContext,
    link_for: Callable[[str, str], str],
) -> None:
    """Email a reset link when `email` names an eligible account; say nothing either way.

    `link_for(uidb64, token)` returns the absolute URL for the mail. The per-address limit
    (`PASSWORD_RESET_EMAIL_LIMIT` an hour) is keyed on what was typed, so a real and an unknown
    address are limited the same way and a victim's inbox cannot be flooded. Whatever happens,
    exactly one audit row is written, so the two paths do the same database work up to the mail.
    """
    normalized = normalize_email_address(email)[:_EMAIL_MAX]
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
    if user is not None and is_privileged(user):
        user = None
    with transaction.atomic():
        key = str(user.public_id) if user is not None else UNKNOWN_ACCOUNT
        record(ctx, RESET_REQUESTED, USER_MODEL, key, None, None)
        if user is not None:
            uidb64, token = reset_token_for(user)
            enqueue_email(
                recipient=user.email,
                template_key=RESET_EMAIL_TEMPLATE,
                language=user.preferred_language,
                context={
                    "reset_url": link_for(uidb64, token),
                    "expires_minutes": reset_lifetime_seconds() // 60,
                },
            )


def complete_reset(uidb64: str, token: str, new_password: str, *, ctx: AuditContext) -> User:
    """Set the new password behind a usable link, once.

    Raises `InvalidResetLink` for any bad link and Django's `ValidationError` for a refused
    password (nothing changes and the link stays usable). The user row is locked and the token
    checked again, so two parallel submissions cannot both succeed.
    """
    with transaction.atomic():
        candidate = _user_for(uidb64, token)
        if candidate is None:
            raise InvalidResetLink
        user = User.objects.select_for_update().get(pk=candidate.pk)
        if not _generator.check_token(user, token):
            raise InvalidResetLink
        complete_password_reset(user, new_password, ctx=ctx)
        record(ctx, RESET_COMPLETED, USER_MODEL, str(user.public_id), None, None)
    return user

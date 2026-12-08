"""Account services: business logic shared by views, API and commands."""

import datetime as dt
import hmac
import logging
import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from contextvars import ContextVar, Token
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import urlencode

import django_otp
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.contrib.auth.password_validation import validate_password
from django.contrib.sessions.backends.base import SessionBase
from django.contrib.sessions.models import Session
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Model
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.module_loading import import_string
from django_otp.oath import TOTP as OathTOTP
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.util import random_hex

from apps.core.alerts import raise_alert
from apps.core.audit import AuditContext, record, user_context
from apps.core.changeset import ChangeSet
from apps.core.i18n import configured_languages
from apps.core.models import AuditLog
from apps.core.opschecks import Alert
from apps.core.privacy import keyed_hash
from apps.core.services import (
    NoPlatformOperator,
    audit_changes,
    clear_throttle,
    consume_rate_limit,
    current_operator,
    enqueue_email,
    holds_permission,
    record_throttle_failure,
    run_mutation,
    save_audited,
    throttle_state,
)
from apps.core.throttling import BackoffPolicy, ThrottleState, ip_bucket

from . import engine
from .models import (
    ActionLinkIssue,
    ActionLinkUse,
    PasskeyDevice,
    RecoveryCode,
    RecoveryCodeDevice,
    User,
    UserSession,
    normalize_email_address,
)
from .session_store import SESSION_GENERATION_KEY, SessionStore

logger = logging.getLogger(__name__)

# --- Login and registration protection (CORE.5, spec 02 "Authentication")
#
# Lockouts are keyed on what the client submitted, whether or not an account exists, so the
# behaviour (and the generic error) is the same for real and unknown emails: no enumeration.

ACCOUNT_LOCKOUT = BackoffPolicy(
    free_attempts=5,
    first_lock=dt.timedelta(minutes=1),
    max_lock=dt.timedelta(hours=1),
    forget_after=dt.timedelta(hours=24),
)
# Offices and mobile carriers put many people behind one address: more room before a lock.
IP_LOCKOUT = BackoffPolicy(
    free_attempts=20,
    first_lock=dt.timedelta(minutes=1),
    max_lock=dt.timedelta(hours=1),
    forget_after=dt.timedelta(hours=24),
)
# Every registration POST counts, successful or not.
REGISTRATION_LIMIT = BackoffPolicy(
    free_attempts=5,
    first_lock=dt.timedelta(minutes=15),
    max_lock=dt.timedelta(hours=24),
    forget_after=dt.timedelta(hours=24),
)

LOGIN_SUCCEEDED = "accounts.login.succeeded"
LOGIN_FAILED = "accounts.login.failed"
LOCKED_OUT = "accounts.login.locked_out"
REGISTRATION_RATE_LIMITED = "accounts.registration.rate_limited"
THROTTLE_MODEL = "core.throttle"
USER_MODEL = "accounts.user"
UNKNOWN_ACCOUNT = "unknown"  # target key of a failed login that named no account
_EMAIL_MAX = 254


ACCOUNT_KEY_PREFIX = "login:account:"
AUDIT_ACCOUNT_PURPOSE = "audit-login-account"


def _account_key(identifier: str | None) -> str | None:
    if identifier is None:
        return None
    normalized = normalize_email_address(identifier)[:_EMAIL_MAX]
    return f"{ACCOUNT_KEY_PREFIX}{normalized}" if normalized else None


def _ip_key(scope: str, ip: str | None) -> str | None:
    bucket = ip_bucket(ip)
    return f"{scope}:ip:{bucket}" if bucket else None


def login_throttle_keys(identifier: str | None, ip: str | None) -> dict[str, BackoffPolicy]:
    """The throttle keys a login attempt counts against, with their policies."""
    keys: dict[str, BackoffPolicy] = {}
    if account := _account_key(identifier):
        keys[account] = ACCOUNT_LOCKOUT
    if address := _ip_key("login", ip):
        keys[address] = IP_LOCKOUT
    return keys


def _retry_after(keys: list[str], now: dt.datetime) -> dt.timedelta:
    return max(
        (throttle_state(key, now=now).retry_after(now) for key in keys),
        default=dt.timedelta(0),
    )


def _audit_new_lock(
    key: str,
    before: ThrottleState,
    after: ThrottleState,
    *,
    action: str,
    ip: str | None,
    now: dt.datetime,
) -> None:
    if before.is_locked(now) or not after.is_locked(now):
        return
    ctx = AuditContext(actor_label="anonymous", source=AuditLog.Source.SYSTEM, ip=ip)
    if key.startswith(ACCOUNT_KEY_PREFIX):
        # The audit table is append-only: never write the address into it (CMP.4).
        key = ACCOUNT_KEY_PREFIX + keyed_hash(
            key.removeprefix(ACCOUNT_KEY_PREFIX), purpose=AUDIT_ACCOUNT_PURPOSE
        )
    snapshot = {"failures": before.failures, "locked_until": before.locked_until}
    record(
        ctx,
        action,
        THROTTLE_MODEL,
        key[:200],
        snapshot,
        {"failures": after.failures, "locked_until": after.locked_until},
    )


def login_retry_after(
    identifier: str | None, ip: str | None, *, now: dt.datetime | None = None
) -> dt.timedelta:
    """How long until this account and IP may try again; zero when login is allowed."""
    return _retry_after(list(login_throttle_keys(identifier, ip)), now or timezone.now())


def record_failed_login(
    identifier: str | None, ip: str | None, *, now: dt.datetime | None = None
) -> None:
    """Count a failed login against the account and the IP; audit every lock that starts.

    Attempts made while a lock is running are refused before any password check, so they
    carry no information and are not counted: a lock never extends itself.
    """
    now = now or timezone.now()
    keys = login_throttle_keys(identifier, ip)
    if not keys or _retry_after(list(keys), now):
        return
    for key, policy in keys.items():
        before, after = record_throttle_failure(key, policy, now=now)
        _audit_new_lock(key, before, after, action=LOCKED_OUT, ip=ip, now=now)
    _audit_failed_login(identifier, ip)


def _audit_failed_login(identifier: str | None, ip: str | None) -> None:
    """Audit a counted failure against the account it named, if any (SEC.4).

    What was typed for an unknown account is not stored: it may be a typo of a real address,
    or a password typed in the wrong field.
    """
    normalized = normalize_email_address(identifier or "")
    user = User.objects.filter(email=normalized).only("public_id").first() if normalized else None
    ctx = AuditContext(actor_label="anonymous", source=AuditLog.Source.SYSTEM, ip=ip)
    key = str(user.public_id) if user is not None else UNKNOWN_ACCOUNT
    record(ctx, LOGIN_FAILED, USER_MODEL, key, None, None)


def record_successful_login(user: User, *, ctx: AuditContext) -> None:
    """Audit the login and reset the account counter. The IP counter only decays: resetting
    it would let one valid account launder an IP that keeps guessing other accounts' passwords.
    """
    record(ctx, LOGIN_SUCCEEDED, USER_MODEL, str(user.public_id), None, None)
    if account := _account_key(user.get_username()):
        clear_throttle(account)


def registration_retry_after(ip: str | None, *, now: dt.datetime | None = None) -> dt.timedelta:
    key = _ip_key("register", ip)
    return _retry_after([key] if key else [], now or timezone.now())


def record_registration_attempt(ip: str | None, *, now: dt.datetime | None = None) -> None:
    key = _ip_key("register", ip)
    if key is None:
        return
    now = now or timezone.now()
    before, after = record_throttle_failure(key, REGISTRATION_LIMIT, now=now)
    _audit_new_lock(key, before, after, action=REGISTRATION_RATE_LIMITED, ip=ip, now=now)


def set_preferred_language(user: User, language: str, *, dry_run: bool = False) -> ChangeSet:
    """Remember the user's language for emails and documents (spec 09 §9.2).

    Not a sensitive mutation, so no AuditLog entry.
    """
    if language not in configured_languages():
        raise ValueError(f"Language {language!r} is not configured in settings.LANGUAGES")
    changeset = ChangeSet()
    changeset.update(
        "accounts.user",
        str(user.public_id),
        {"preferred_language": user.preferred_language},
        {"preferred_language": language},
    )
    if not dry_run and not changeset.is_empty:
        user.preferred_language = language
        user.save(update_fields=["preferred_language", "updated_at"])
    return changeset


# --- Multi-factor authentication (CORE.4, spec 02 §2.2)

ENROLLED = "accounts.mfa.enrolled"
DEVICE_REMOVED = "accounts.mfa.device_removed"
DISABLED = "accounts.mfa.disabled"
RECOVERY_CODES_GENERATED = "accounts.mfa.recovery_codes_generated"
RECOVERY_CODE_USED = "accounts.mfa.recovery_code_used"

TOTP = "totp"
PASSKEY = "passkey"
RECOVERY_CODES = "recovery_codes"
DEVICE_KINDS: Mapping[str, type[Model]] = {
    TOTP: TOTPDevice,
    PASSKEY: PasskeyDevice,
    RECOVERY_CODES: RecoveryCodeDevice,
}

type SecondFactor = TOTPDevice | PasskeyDevice
type AnyDevice = TOTPDevice | PasskeyDevice | RecoveryCodeDevice


class MfaError(ValueError):
    """An MFA operation was refused (wrong code, already confirmed device, ...)."""


class MfaPolicyError(MfaError):
    """The operation would leave a user who must use MFA without a second factor."""


def mfa_required(user: AbstractBaseUser | AnonymousUser) -> bool:
    """Whether `user` must verify a second factor before using the site or the admin.

    Staff and superusers always must. Each dotted path in `settings.MFA_REQUIRED_POLICIES`
    names a `check(user) -> bool` that adds more roles (vendor members: `is_vendor_member`);
    extra checks can only add requirements, never lift them.
    """
    if not user.is_authenticated:
        return False
    if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
        return True
    return any(import_string(path)(user) for path in settings.MFA_REQUIRED_POLICIES)


def kind_of(device: AnyDevice) -> str:
    for kind, model in DEVICE_KINDS.items():
        if isinstance(device, model):
            return kind
    raise TypeError(f"not an MFA device: {device!r}")


def _label(device: Model) -> str:
    return device._meta.label_lower


def _key(device: AnyDevice) -> str:
    public_id = getattr(device, "public_id", None)
    return str(public_id if public_id is not None else device.pk)


def _snapshot(device: AnyDevice) -> dict[str, Any]:
    return {"kind": kind_of(device), "name": device.name, "user": str(device.user.public_id)}


def second_factors(user: User) -> list[SecondFactor]:
    """Confirmed factors that can verify a login (recovery codes are a fallback, not a factor)."""
    totp: list[SecondFactor] = list(TOTPDevice.objects.filter(user=user, confirmed=True))
    passkeys: list[SecondFactor] = list(PasskeyDevice.objects.filter(user=user, confirmed=True))
    return totp + passkeys


def has_second_factor(user: User) -> bool:
    return (
        TOTPDevice.objects.filter(user=user, confirmed=True).exists()
        or PasskeyDevice.objects.filter(user=user, confirmed=True).exists()
    )


def unused_recovery_codes(user: User) -> int:
    return RecoveryCode.objects.filter(device__user=user, used_at__isnull=True).count()


@dataclass(frozen=True)
class RecoveryCodes:
    """The new plain codes are returned once, to be shown once; only their hashes are stored."""

    changeset: ChangeSet
    codes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Enrolment:
    device: SecondFactor
    recovery_codes: list[str]  # new codes when this enrolment created the user's first set


def regenerate_recovery_codes(
    user: User, *, ctx: AuditContext, dry_run: bool = False
) -> RecoveryCodes:
    """Replace every recovery code of `user` with a new set (the old ones stop working)."""
    device = RecoveryCodeDevice.objects.filter(user=user).first()
    now = timezone.now()
    changeset = ChangeSet()
    changeset.update(
        _label(device) if device else "accounts.recoverycodedevice",
        str(device.public_id) if device else str(user.public_id),
        {
            "unused_codes": unused_recovery_codes(user),
            "issued_at": device.updated_at if device else None,
        },
        {"unused_codes": engine.RECOVERY_CODE_COUNT, "issued_at": now},
    )
    codes = [] if dry_run else engine.generate_recovery_codes()

    def apply() -> None:
        target, _ = RecoveryCodeDevice.objects.select_for_update().get_or_create(
            user=user, defaults={"name": "Recovery codes", "confirmed": True}
        )
        target.codes.all().delete()
        RecoveryCode.objects.bulk_create(
            RecoveryCode(device=target, code_hash=engine.hash_recovery_code(code)) for code in codes
        )
        target.throttle_reset(commit=False)
        target.save()

    run_mutation(changeset, apply, ctx=ctx, action=RECOVERY_CODES_GENERATED, dry_run=dry_run)
    return RecoveryCodes(changeset, codes)


def _after_enrolment(device: SecondFactor, ctx: AuditContext) -> Enrolment:
    """Audit a confirmed factor; give the user a first set of recovery codes if they have none."""
    record(ctx, ENROLLED, _label(device), _key(device), None, _snapshot(device))
    end_sessions_after_change(device.user, reason="mfa_added", ctx=ctx)  # CORE.24
    codes: list[str] = []
    if not RecoveryCodeDevice.objects.filter(user=device.user).exists():
        codes = regenerate_recovery_codes(device.user, ctx=ctx).codes
    return Enrolment(device, codes)


def start_totp_enrolment(user: User, pending_id: int | None = None) -> TOTPDevice:
    """The pending (unconfirmed) authenticator-app device of one enrolment.

    `pending_id` is the device this enrolment created earlier (the caller keeps it in the
    session). Any other unconfirmed device of the user is deleted and a fresh one with a new
    key is created, so a secret recorded in one session can never be confirmed from another.
    """
    with transaction.atomic():
        pending = TOTPDevice.objects.select_for_update().filter(user=user, confirmed=False)
        if pending_id is not None:
            device = pending.filter(pk=pending_id).first()
            if device is not None:
                return device
        pending.delete()
        return TOTPDevice.objects.create(user=user, name="Authenticator app", confirmed=False)


def confirm_totp_device(device: TOTPDevice, token: str, *, ctx: AuditContext) -> Enrolment:
    """Confirm a pending device with a code from the app. Verifying consumes the code, so this
    service has no dry-run."""
    with transaction.atomic():
        locked = TOTPDevice.objects.select_for_update().get(pk=device.pk)
        if locked.confirmed:
            raise MfaError("device already confirmed")
        if not locked.verify_token(token):
            raise MfaError("invalid code")
        locked.confirmed = True
        locked.save(update_fields=["confirmed"])
        return _after_enrolment(locked, ctx)


# An authenticator app enrolled before its account exists (VEN.24: the vendor claim page creates
# the account and its second factor in one step). The caller keeps the pending key in the
# session, shows it, checks the first code, then creates the account and enrols the key.


def new_totp_key() -> str:
    """A fresh authenticator-app key (hex, as `TOTPDevice.key` stores it)."""
    return str(random_hex(20))


def pending_totp_device(key: str, email: str) -> TOTPDevice:
    """An unsaved device for a pending key: its `config_url` and `bin_key` for the QR code."""
    return TOTPDevice(key=key, user=User(email=email), name="Authenticator app", confirmed=False)


def totp_key_time_step(key: str, token: str) -> int | None:
    """The time step at which a pending key accepts `token` (within the usual tolerance)."""
    device = TOTPDevice(key=key)
    try:
        code = int(token.strip())
    except ValueError:
        return None
    totp = OathTOTP(device.bin_key, device.step, device.t0, device.digits, device.drift)
    for offset in range(-device.tolerance, device.tolerance + 1):
        totp.drift = device.drift + offset
        if totp.token() == code:
            return int(totp.t())
    return None


def enrol_totp_key(user: User, key: str, *, time_step: int, ctx: AuditContext) -> Enrolment:
    """Store a pending key whose code was checked at `time_step` as the confirmed device of
    `user` (no replay of that code), audited, with a first set of recovery codes."""
    device = TOTPDevice.objects.create(
        user=user, key=key, name="Authenticator app", confirmed=True, last_t=time_step
    )
    return _after_enrolment(device, ctx)


def verify_totp(user: User, token: str) -> TOTPDevice | None:
    """The confirmed device of `user` that accepts `token` (throttled, no replay), if any."""
    for device in TOTPDevice.objects.filter(user=user, confirmed=True).order_by("id"):
        verified = django_otp.verify_token(user, device.persistent_id, token)
        if verified is not None:
            return verified
    return None


def use_recovery_code(user: User, code: str, *, ctx: AuditContext) -> RecoveryCodeDevice | None:
    """Consume one recovery code of `user`; audited, since it bypasses the usual factor."""
    with transaction.atomic():
        device = (
            RecoveryCodeDevice.objects.select_for_update().filter(user=user, confirmed=True).first()
        )
        if device is None:
            return None
        before = device.codes.filter(used_at__isnull=True).count()
        if not device.verify_token(code):
            return None
        record(
            ctx,
            RECOVERY_CODE_USED,
            _label(device),
            _key(device),
            {"unused_codes": before},
            {"unused_codes": before - 1},
        )
    return device


def register_passkey(
    user: User, passkey: engine.RegisteredPasskey, *, name: str, ctx: AuditContext
) -> Enrolment:
    """Store a verified WebAuthn registration as a confirmed second factor."""
    with transaction.atomic():
        if PasskeyDevice.objects.filter(credential_id=passkey.credential_id).exists():
            raise engine.PasskeyError("credential already registered")
        device = PasskeyDevice.objects.create(
            user=user,
            name=(name.strip() or "Passkey")[:64],
            confirmed=True,
            credential_id=passkey.credential_id,
            public_key=passkey.public_key,
            sign_count=passkey.sign_count,
            transports=passkey.transports,
            aaguid=passkey.aaguid,
            backed_up=passkey.backed_up,
        )
        return _after_enrolment(device, ctx)


def authenticate_passkey(
    user: User,
    rp: engine.RelyingParty,
    credential: Mapping[str, Any],
    *,
    challenge: bytes,
    require_user_verification: bool = False,
) -> PasskeyDevice:
    """Verify an assertion from one of `user`'s passkeys and advance its counter."""
    credential_id = engine.credential_id_from(credential)
    with transaction.atomic():
        device = (
            PasskeyDevice.objects.select_for_update()
            .filter(user=user, confirmed=True, credential_id=credential_id)
            .first()
        )
        if device is None:
            raise engine.PasskeyError("unknown credential")
        device.sign_count = engine.verify_passkey_authentication(
            rp,
            credential,
            challenge=challenge,
            public_key=bytes(device.public_key),
            sign_count=device.sign_count,
            require_user_verification=require_user_verification,
        )
        device.last_used_at = timezone.now()
        device.save(update_fields=["sign_count", "last_used_at", "updated_at"])
    return device


def remove_device(device: AnyDevice, *, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Remove one factor. Removing the last one disables MFA, which required roles may not do."""
    user = device.user
    kind = kind_of(device)
    others = [d for d in second_factors(user) if (type(d), d.pk) != (type(device), device.pk)]
    disabling = kind != RECOVERY_CODES and not others
    if disabling and mfa_required(user):
        raise MfaPolicyError("a user who must use MFA cannot remove their last second factor")
    recovery = RecoveryCodeDevice.objects.filter(user=user).first() if disabling else None

    changeset = ChangeSet()
    changeset.delete(_label(device), _key(device), _snapshot(device))
    if recovery is not None:
        changeset.delete(_label(recovery), _key(recovery), _snapshot(recovery))
    if dry_run:
        return changeset
    with transaction.atomic():
        before = _snapshot(device)
        key = _key(device)
        device.delete()
        record(ctx, DEVICE_REMOVED, _label(device), key, before, None)
        end_sessions_after_change(user, reason="mfa_removed", ctx=ctx)  # CORE.24
        if disabling:
            if recovery is not None:
                recovery.delete()
            factors = sorted({kind} | ({RECOVERY_CODES} if recovery else set()))
            record(ctx, DISABLED, "accounts.user", str(user.public_id), {"factors": factors}, None)
    return changeset


def removal_weakens_mfa(device: AnyDevice) -> bool:
    """Removing `device` would disable MFA or remove the user's last passkey (D-32 critical)."""
    kind = kind_of(device)
    if kind == RECOVERY_CODES:
        return False
    others = [
        d for d in second_factors(device.user) if (type(d), d.pk) != (type(device), device.pk)
    ]
    if not any(kind_of(d) != RECOVERY_CODES for d in others):
        return True
    return kind == PASSKEY and not any(kind_of(d) == PASSKEY for d in others)


def reset_mfa(user: User, *, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Delete every factor and recovery code of `user` (lost device, offboarding).

    A required-role user is sent back to enrolment on their next request. Every session of the
    user ends, the caller's own included (CORE.24): a stolen session must never reach the
    enrolment page and bind the attacker's own authenticator.
    """
    devices: list[AnyDevice] = [
        *TOTPDevice.objects.filter(user=user),
        *PasskeyDevice.objects.filter(user=user),
        *RecoveryCodeDevice.objects.filter(user=user),
    ]
    changeset = ChangeSet()
    for device in devices:
        changeset.delete(_label(device), _key(device), _snapshot(device))
    if dry_run:
        return changeset
    if changeset.is_empty:
        end_sessions(user, reason="mfa_reset", ctx=ctx)  # CORE.24: no factor, still none kept
        return changeset
    factors = sorted({kind_of(device) for device in devices})
    with transaction.atomic():
        for device in devices:
            device.delete()
        record(ctx, DISABLED, "accounts.user", str(user.public_id), {"factors": factors}, None)
        end_sessions(user, reason="mfa_reset", ctx=ctx)  # CORE.24: none kept
    return changeset


VERIFIED = "accounts.mfa.verified"
VERIFICATION_FAILED = "accounts.mfa.verification_failed"
VERIFICATION_METHODS = frozenset({TOTP, PASSKEY, "recovery"})


def record_mfa_verified(device: AnyDevice, *, ctx: AuditContext) -> None:
    """Audit that `device` verified its user's session (login, step-up or enrolment)."""
    record(ctx, VERIFIED, USER_MODEL, str(device.user.public_id), None, {"kind": kind_of(device)})


def record_mfa_failure(user: User, method: str, *, ctx: AuditContext) -> None:
    """Audit a refused second-factor code or passkey: the password was already right."""
    after = {"method": method if method in VERIFICATION_METHODS else "unknown"}
    record(ctx, VERIFICATION_FAILED, USER_MODEL, str(user.public_id), None, after)


# --- Staff changes to users, groups and permissions (SEC.4)
#
# The admin saves these through the services below, so every change to an account's identity,
# flags, credentials or permissions is audited with before/after. No password hash is stored.

USER_CREATED = "accounts.user.created"
USER_UPDATED = "accounts.user.updated"
USER_DELETED = "accounts.user.deleted"
CREDENTIAL_CHANGED = "accounts.user.password_changed"
ACCESS_CHANGED = "accounts.user.access_changed"
USER_FIELDS = (
    "email",
    "full_name",
    "preferred_language",
    "is_active",
    "is_staff",
    "is_superuser",
)

GROUP_MODEL = "auth.group"
GROUP_CREATED = "auth.group.created"
GROUP_UPDATED = "auth.group.updated"
GROUP_DELETED = "auth.group.deleted"
GROUP_ACCESS_CHANGED = "auth.group.access_changed"


def _permission_labels(permissions: Iterable[Permission]) -> list[str]:
    return sorted(f"{p.content_type.app_label}.{p.codename}" for p in permissions)


def user_snapshot(user: User) -> dict[str, Any]:
    return {
        **{name: getattr(user, name) for name in USER_FIELDS},
        "has_usable_password": user.has_usable_password(),
    }


def access_snapshot(user: User) -> dict[str, Any]:
    """The user's groups and direct permissions, as stored."""
    if user.pk is None:
        return {"groups": [], "user_permissions": []}
    return {
        "groups": sorted(user.groups.values_list("name", flat=True)),
        "user_permissions": _permission_labels(
            user.user_permissions.select_related("content_type")
        ),
    }


# A change to one of these ends the user's other sessions (CORE.24), with this reason.
_SESSION_FIELDS = {
    "email": "email",
    "is_active": "account",
    "is_staff": "account",
    "is_superuser": "account",
}


def save_user(user: User, *, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Create or update `user` (profile, active, staff and superuser flags), audited.

    A new email address or a changed active, staff or superuser flag ends the user's other
    sessions (CORE.24): the current one stays only when the user changed their own account.
    """
    with transaction.atomic():
        changes = save_audited(
            user,
            user_snapshot,
            key=str(user.public_id),
            ctx=ctx,
            created=USER_CREATED,
            updated=USER_UPDATED,
            dry_run=dry_run,
        )
        updates = [change for change in changes.changes if change.before is not None]
        changed = {name for change in updates for name in change.fields}
        reasons = sorted({_SESSION_FIELDS[name] for name in changed if name in _SESSION_FIELDS})
        if reasons and not dry_run:
            end_sessions_after_change(user, reason=",".join(reasons), ctx=ctx)
    return changes


def record_access_change(
    user: User, before: Mapping[str, Any], *, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Audit group and permission changes a form has just saved (in the same transaction)."""
    changeset = ChangeSet()
    changeset.update(USER_MODEL, str(user.public_id), before, access_snapshot(user))
    if dry_run:
        return changeset
    audit_changes(changeset, ctx=ctx, action=ACCESS_CHANGED)
    if not changeset.is_empty:
        end_sessions_after_change(user, reason="role", ctx=ctx)  # CORE.24
    return changeset


def record_password_change(
    user: User, *, had_usable_password: bool, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Audit a password set by staff, for someone else or themselves.

    Only whether a usable password exists is stored, never the hash. The user's other sessions
    end (CORE.24); the current one stays only when the user changed their own password.
    """
    changeset = ChangeSet()
    changeset.update(
        USER_MODEL,
        str(user.public_id),
        {"has_usable_password": had_usable_password, "password": "previous"},
        {"has_usable_password": user.has_usable_password(), "password": "new"},
    )
    if dry_run:
        return changeset
    record(
        ctx,
        CREDENTIAL_CHANGED,
        USER_MODEL,
        str(user.public_id),
        {"has_usable_password": had_usable_password},
        {"has_usable_password": user.has_usable_password()},
    )
    _clear_breached_password(user)  # CORE.28: a new password lifts the forced change
    end_sessions_after_change(user, reason="password", ctx=ctx)
    return changeset


# --- Breached password at sign-in (CORE.28, owner decision Q-11)
#
# The check itself runs in `backends.BreachCheckBackend`, the one place that sees the password;
# a sign-in that completes (`user_logged_in`) then records what it found. Only a timestamp is
# stored on the user, never the password or a hash of it, and there is no automatic block: the
# user must choose a new password before any other page (`BreachedPasswordMiddleware`).

BREACH_FOUND = "accounts.user.password_breached"
BREACH_NOTICE_TEMPLATE = "accounts.breached_password"


def record_breached_password(
    user: User, *, privileged: bool, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Flag `user` after a sign-in found the password in a known breach, audited.

    `privileged` (a role that must use MFA: every vendor member, staff, editors) also queues a
    notice to the platform operator's support address through the outbox, in the same
    transaction. An account already flagged changes nothing.
    """
    changeset = ChangeSet()
    if user.password_breached_at is not None:
        return changeset
    now = timezone.now()
    changeset.update(
        USER_MODEL,
        str(user.public_id),
        {"password_breached_at": None},
        {"password_breached_at": now.isoformat()},
    )
    if dry_run:
        return changeset
    with transaction.atomic():
        User.objects.filter(pk=user.pk).update(password_breached_at=now)
        user.password_breached_at = now
        record(
            ctx,
            BREACH_FOUND,
            USER_MODEL,
            str(user.public_id),
            None,
            {"privileged": privileged},
        )
        if privileged:
            _notify_breached_password(user, now)
    return changeset


def _notify_breached_password(user: User, when: dt.datetime) -> None:
    try:
        recipient = current_operator().support_email.strip()
    except NoPlatformOperator:
        recipient = ""
    if not recipient:
        logger.warning(
            "user %s signed in with a breached password and no platform support email is "
            "configured: no staff notice sent",
            user.public_id,
        )
        return
    enqueue_email(
        recipient=recipient,
        template_key=BREACH_NOTICE_TEMPLATE,
        language=settings.LANGUAGE_CODE,
        context={"user_email": user.email, "user_id": str(user.public_id)},
        idempotency_key=f"accounts:breached:{user.public_id}:{int(when.timestamp())}",
    )


def _clear_breached_password(user: User) -> None:
    """Lift the forced change once a new password is set (part of the audited change)."""
    User.objects.filter(pk=user.pk, password_breached_at__isnull=False).update(
        password_breached_at=None
    )
    user.password_breached_at = None


# --- Unlocking an account (CORE.8, owner decision Q-18)
#
# Only the account counter is cleared. The IP counter stays: it is shared by everyone behind
# the address, and clearing it would let one unlock launder a guessing client.

ACCOUNT_UNLOCKED = "accounts.user.unlocked"  # by platform staff
ACCOUNT_UNLOCKED_BY_RESET = "accounts.user.unlocked_by_reset"  # by a completed password reset
# The platform staff permission (Q-34). The same string as `PLATFORM_STAFF_PERMISSION` in
# `apps.vendors.scoping`; accounts must not import vendors, so a guard test pins both.
UNLOCK_PERMISSION = "vendors.view_all_vendors"
# Who may unlock (spec 02 CORE.18 matrix: the audited Support action): the Support role and the
# platform owner. Another role's platform-wide read of vendors (view_all_vendors) is not enough.
UNLOCK_ROLE_PERMISSIONS = ("manager.platform_support", "core.platform_owner")


def _account_lock_changeset(user: User, now: dt.datetime) -> tuple[ChangeSet, str | None]:
    """The change that clears `user`'s login counter; empty when there is nothing to clear."""
    changeset = ChangeSet()
    key = _account_key(user.get_username())
    if key is None:
        return changeset, None
    state = throttle_state(key, now=now)
    if state.failures or state.is_locked(now):
        changeset.update(
            THROTTLE_MODEL,
            key[:200],
            {
                "user": str(user.public_id),
                "failures": state.failures,
                "locked_until": state.locked_until,
            },
            {"user": str(user.public_id), "failures": 0, "locked_until": None},
        )
    return changeset, key


def unlock_account(
    user: User, *, actor: User, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Clear the login lockout of `user`, audited. Platform staff only.

    The actor must be active and hold the Support or platform owner role permission and
    `vendors.view_all_vendors` (superusers pass through).
    The refusal is the same whatever the target's state, so it reveals nothing
    about it. A target that is not locked is a no-op without an audit entry.

    The audit actor is always `actor`: `ctx` only supplies the IP and request id. Platform staff
    may unlock customers and vendor members; only a superuser unlocks a staff or superuser
    account, because the lockout protects privileged accounts from brute force (lane-a, #86;
    same rule as the staff password and MFA reset). Every refusal is the same exception.
    """
    privileged = user.is_staff or user.is_superuser
    allowed = actor.is_active and (
        actor.is_superuser or holds_permission(actor, *UNLOCK_ROLE_PERMISSIONS)
    )
    if not (allowed and actor.has_perm(UNLOCK_PERMISSION)):
        raise PermissionDenied
    if privileged and not actor.is_superuser:
        raise PermissionDenied
    audit = replace(user_context(actor, ctx.ip), request_id=ctx.request_id)
    return _clear_account_lock(user, ctx=audit, action=ACCOUNT_UNLOCKED, dry_run=dry_run)


def _clear_account_lock(user: User, *, ctx: AuditContext, action: str, dry_run: bool) -> ChangeSet:
    changeset, key = _account_lock_changeset(user, timezone.now())

    def apply() -> None:
        if key is not None:
            clear_throttle(key)

    return run_mutation(changeset, apply, ctx=ctx, action=action, dry_run=dry_run)


def complete_password_reset(
    user: User, new_password: str, *, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Set the new password of a COMPLETED reset and clear the account's lockout (Q-18).

    SECURITY: this has no authorization of its own. Only the reset confirm step may call it, after
    the link token is validated; never a request step, a form without a token or any other view.

    Call it only once the reset link was verified and the form submitted; a reset request
    proves nothing and must never reach this function. The password goes through the
    configured validators first: a refused password changes and unlocks nothing. Both changes
    are audited (no hash is stored), atomically.
    """
    validate_password(new_password, user)
    changeset, key = _account_lock_changeset(user, timezone.now())
    changeset.update(
        USER_MODEL,
        str(user.public_id),
        {"has_usable_password": user.has_usable_password()},
        {"has_usable_password": True},
    )
    if dry_run:
        return changeset
    with transaction.atomic():
        had_usable = user.has_usable_password()
        user.set_password(new_password)
        user.save(update_fields=["password", "updated_at"])
        record_password_change(user, had_usable_password=had_usable, ctx=ctx)
        if key is not None:
            _clear_account_lock(user, ctx=ctx, action=ACCOUNT_UNLOCKED_BY_RESET, dry_run=False)
    return changeset


def delete_user(user: User, *, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Delete `user` with their second factors (cascade), audited with what they held."""
    devices: list[AnyDevice] = [
        *TOTPDevice.objects.filter(user=user),
        *PasskeyDevice.objects.filter(user=user),
        *RecoveryCodeDevice.objects.filter(user=user),
    ]
    before = {
        **user_snapshot(user),
        **access_snapshot(user),
        "mfa_factors": sorted({kind_of(device) for device in devices}),
    }
    changeset = ChangeSet()
    changeset.delete(USER_MODEL, str(user.public_id), before)
    return run_mutation(changeset, user.delete, ctx=ctx, action=USER_DELETED, dry_run=dry_run)


def group_snapshot(group: Group) -> dict[str, Any]:
    return {"name": group.name}


def group_access_snapshot(group: Group) -> dict[str, Any]:
    if group.pk is None:
        return {"permissions": []}
    return {"permissions": _permission_labels(group.permissions.select_related("content_type"))}


def save_group(group: Group, *, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Create or rename a group, audited. Groups have no public id: the key is the (unique)
    name at the time of the change; a rename shows the old name in `before`."""
    return save_audited(
        group,
        group_snapshot,
        key=group.name,
        ctx=ctx,
        created=GROUP_CREATED,
        updated=GROUP_UPDATED,
        dry_run=dry_run,
    )


def record_group_access_change(
    group: Group, before: Mapping[str, Any], *, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    changeset = ChangeSet()
    changeset.update(GROUP_MODEL, group.name, before, group_access_snapshot(group))
    if dry_run:
        return changeset
    audit_changes(changeset, ctx=ctx, action=GROUP_ACCESS_CHANGED)
    if not changeset.is_empty:
        _end_member_sessions(group, ctx=ctx)  # CORE.25: members may have lost `elevate`
    return changeset


def _end_member_sessions(group: Group, *, ctx: AuditContext) -> None:
    """End the sessions (and so the passkey windows) of every member of `group`: a role change
    must not leave a step-up open for staff who just lost the right to it."""
    for member in group.user_set.all():
        end_sessions_after_change(member, reason="role", ctx=ctx)


def delete_group(group: Group, *, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    changeset = ChangeSet()
    changeset.delete(
        GROUP_MODEL, group.name, {**group_snapshot(group), **group_access_snapshot(group)}
    )
    members = list(group.user_set.all()) if not dry_run else []

    def apply() -> None:
        group.delete()
        for member in members:  # CORE.25: they lost the group's permissions
            end_sessions_after_change(member, reason="role", ctx=ctx)

    return run_mutation(changeset, apply, ctx=ctx, action=GROUP_DELETED, dry_run=dry_run)


# --- Secure action links (CORE.15, spec 02 "Secure action links")
#
# An email asks a user to act on one object (approve a proposal, answer a reminder). Its link
# carries a token signed with Django's signing (HMAC with SECRET_KEY, a salt of its own,
# constant-time signature check) and bound to a purpose, the object, the recipient and the
# object version. The app that owns the object registers its purpose (`register_action_purpose`)
# in its AppConfig.ready, so accounts never imports it. A GET only shows a "Continue" page; the
# Continue POST spends the token's single sign-in use; the action page itself needs a step-up.
# A link also carries its issue generation and a stamp of the recipient's password: issuing a
# newer link for the same object and recipient, or a password change, revokes it.
#
# Email-bound purposes (VEN.24) serve a recipient who has no account yet (a vendor claimed by
# its legal email of record). The token binds a digest of the address the purpose names
# (`email_of`), never an address the caller passes; the Continue POST signs nobody in, it only
# opens the link in the session (`email_bound_link`), and the owning app spends the single use
# when its action completes (`spend_email_bound_link`).

ACTION_LINK_SALT = "mpmv.accounts.action-link"
ACTION_LINK_SIGNED_IN = "accounts.action_link.signed_in"
ACTION_LINK_REFUSED = "accounts.action_link.refused"
ACTION_LINK_OPENED = "accounts.action_link.opened"
ACTION_LINK_SENT = "accounts.action_link.sent"
ACTION_LINK_REVOKED = "accounts.action_link.revoked"  # CORE.19: a cancelled batch
# Refusals with no account to attach them to (a bad signature, a recipient that does not exist)
# are logged here, not audited: anyone can send those, and the Continue POST is rate limited.
ACTION_LINK_LOGGER = "mpmv.accounts.action_links"
_log = logging.getLogger(ACTION_LINK_LOGGER)
# The query parameter that tells the action page which version the link was issued for.
ACTION_VERSION_PARAM = "version"
ACTION_LINK_USED = "accounts.action_link.used"
ACTION_LINK_MODEL = "accounts.actionlinkuse"
ACTION_LINK_SESSION_KEY = "accounts.action_link.opened"
ACTION_LINK_RATE_WINDOW = dt.timedelta(minutes=15)
_ACTION_TOKEN_MAX_LENGTH = 2048


def _nobody(object_key: str, user: User) -> bool:
    return False


@dataclass(frozen=True)
class ActionPurpose:
    """What one kind of action link opens, told by the app that owns the object.

    - `version_of(object_key)`: the object's current version (None when it is gone); a link
      issued for another version is refused.
    - `url_of(object_key)`: the path of the action page (which needs `step_up_required`). A
      usable link leads there with `?version=<the link's version>` (`ACTION_VERSION_PARAM`).
      The page shows that version and puts it in its form; its approve or decline POST must
      call `action_version_matches` and refuse the action when the object changed since.
    - `may_act(object_key, user)`: whether the recipient may still act on the object.
    - `max_age`: seconds a link stays valid; None for `settings.ACTION_LINK_MAX_AGE`.
    - `email_of(object_key)`: set only for an email-bound purpose (VEN.24): the one address
      links of the object go to (None or "" when there is none). Such a link has no recipient
      user, never signs anyone in, and is refused once the object's address changes.
    - `session_free` (CORE.33, password reset): a user-bound link for a visitor with no session.
      The Continue POST refuses it (it never signs anyone in); the owning app opens its own page
      at `link_path(token)`, checks it with `check_action_token` and spends the single use with
      `spend_session_free_link` in the transaction that does the action.
    - `link_path(token)`: the path the emailed link opens instead of the Continue page.
    """

    name: str
    version_of: Callable[[str], object | None]
    url_of: Callable[[str], str]
    may_act: Callable[[str, User], bool] = _nobody
    max_age: int | None = None
    email_of: Callable[[str], str | None] | None = None
    session_free: bool = False
    link_path: Callable[[str], str] | None = None

    @property
    def email_bound(self) -> bool:
        return self.email_of is not None

    def address_of(self, object_key: str) -> str:
        """The email address of record of an email-bound purpose; "" when there is none."""
        return ((self.email_of(object_key) if self.email_of else None) or "").strip()


_ACTION_PURPOSES: dict[str, ActionPurpose] = {}


def register_action_purpose(purpose: ActionPurpose) -> None:
    """Make links of `purpose.name` usable; registering a name again replaces it.

    Raises `ValueError` for a contradictory purpose: `email_of` with `session_free` (an
    email-bound link has no user), or `link_path` without `session_free` (a link that would skip
    the Continue page).
    """
    if purpose.email_of is not None and purpose.session_free:
        raise ValueError(f"{purpose.name!r}: email_of and session_free exclude each other")
    if purpose.link_path is not None and not purpose.session_free:
        raise ValueError(f"{purpose.name!r}: link_path needs session_free")
    _ACTION_PURPOSES[purpose.name] = purpose


@dataclass(frozen=True)
class ActionLinkCheck:
    """The outcome of checking a link: `refusal` is None when it can be used now.

    `email_bound` links (VEN.24) have no `user`: nobody is signed in with them.
    """

    refusal: str | None
    claims: engine.ActionClaims | None = None
    user: User | None = None
    action_url: str | None = None
    email_bound: bool = False
    session_free: bool = False


def _issue_action_claims(
    *,
    purpose: str,
    object_key: str,
    recipient: User | None,
    version: object,
    expires_in: int | None,
    now: float | None,
    dry_run: bool = False,
) -> tuple[str, engine.ActionClaims]:
    registered = _ACTION_PURPOSES.get(purpose)
    if registered is None:
        raise ValueError(f"unknown action link purpose {purpose!r}")
    if registered.email_bound:
        if recipient is not None:
            raise ValueError(f"{purpose!r} links are email-bound: they take no recipient user")
        address = registered.address_of(object_key)
        if not address:
            raise ValueError(f"no email address of record for {purpose!r} {object_key!r}")
        bound_to = engine.email_recipient(address)
        # No account, so no issue record and no password: the owning app revokes these links
        # (version, address of record, single use), and they never sign anyone in.
        generation, stamp = _EMAIL_BOUND_GENERATION, ""
    else:
        if recipient is None:
            raise ValueError(f"{purpose!r} links need a recipient user")
        bound_to = str(recipient.public_id)
        generation = _next_generation(purpose, object_key, recipient, dry_run=dry_run)
        stamp = _password_stamp(recipient)
    claims = engine.new_action_claims(
        purpose=purpose,
        object_key=object_key,
        recipient=bound_to,
        version=version,
        now=time.time() if now is None else now,
        max_age=expires_in or registered.max_age or settings.ACTION_LINK_MAX_AGE,
        generation=generation,
        stamp=stamp,
    )
    payload = engine.action_claims_payload(claims)
    return signing.dumps(payload, salt=ACTION_LINK_SALT, compress=True), claims


_EMAIL_BOUND_GENERATION = 1


def _password_stamp(user: User) -> str:
    """A keyed digest of the user's password hash: it changes with every password change, so a
    link issued before a reset stops working. Keyed, so the token reveals nothing about it."""
    return salted_hmac(
        f"{ACTION_LINK_SALT}.password", user.password, algorithm="sha256"
    ).hexdigest()[:32]


def _next_generation(purpose: str, object_key: str, user: User, *, dry_run: bool) -> int:
    """Count one more link for (purpose, object, user); the older links are then revoked."""
    lookup: dict[str, Any] = {"purpose": purpose, "object_key": object_key, "user": user}
    if dry_run:
        current = ActionLinkIssue.objects.filter(**lookup).values_list("generation", flat=True)
        return (current.first() or 0) + 1
    with transaction.atomic():
        # ON CONFLICT DO NOTHING: two concurrent first issues do not fail on the unique key.
        ActionLinkIssue.objects.bulk_create([ActionLinkIssue(**lookup)], ignore_conflicts=True)
        issue = ActionLinkIssue.objects.select_for_update().get(**lookup)
        issue.generation += 1
        issue.save(update_fields=["generation", "updated_at"])
    return issue.generation


def revoke_action_links(
    purpose: str, object_key: str, user: User, *, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Revoke every link already issued for (purpose, object, user): they fail as REVOKED.

    Moves the link generation, like issuing a new link does, without sending one. Writes
    `accounts.action_link.revoked` (purpose and object, never a token) with `ctx`; a dry run
    writes nothing and only reports the generation change.
    """
    before = (
        ActionLinkIssue.objects.filter(purpose=purpose, object_key=object_key, user=user)
        .values_list("generation", flat=True)
        .first()
        or 0
    )
    changes = ChangeSet()
    changes.update(
        ACTION_LINK_MODEL,
        f"{purpose}:{object_key}",
        {"generation": before},
        {"generation": before + 1},
    )
    return run_mutation(
        changes,
        lambda: _next_generation(purpose, object_key, user, dry_run=False),
        ctx=ctx,
        action=ACTION_LINK_REVOKED,
        dry_run=dry_run,
    )


def _current_generation(claims: engine.ActionClaims, user: User) -> int:
    current = ActionLinkIssue.objects.filter(
        purpose=claims.purpose, object_key=claims.object_key, user=user
    ).values_list("generation", flat=True)
    return current.first() or 0


def issue_action_token(
    *,
    purpose: str,
    object_key: str,
    version: object,
    recipient: User | None = None,
    expires_in: int | None = None,
    now: float | None = None,
) -> str:
    """A signed token for `recipient` to act on `object_key` at `version` (CORE.15).

    It expires after `expires_in` seconds (default: the purpose's, then
    `settings.ACTION_LINK_MAX_AGE`, 72 h). Issuing it revokes the links issued before for the
    same purpose, object and recipient. An email-bound purpose (VEN.24) takes no recipient: the
    token is bound to the address its `email_of` names now. Raises ValueError for an
    unregistered purpose, a missing or unexpected recipient, or an email-bound object without an
    address. The token is a credential: never log it; email it with `send_action_link_email`.
    """
    token, _ = _issue_action_claims(
        purpose=purpose,
        object_key=object_key,
        recipient=recipient,
        version=version,
        expires_in=expires_in,
        now=now,
    )
    return token


def action_link_path(token: str) -> str:
    """The path of the link's "Continue" page."""
    return reverse("action_link:open", args=[token])


def _recipient(public_id: str) -> User | None:
    try:
        return User.objects.filter(public_id=public_id).first()
    except ValidationError:  # not a UUID: cannot come from a token we signed
        return None


def action_version_matches(purpose: str, object_key: str, version: str | None) -> bool:
    """Whether `version` is still the object's current version: the re-check an action page's
    approve or decline POST makes, so a change after the link was opened is never acted on."""
    registered = _ACTION_PURPOSES.get(purpose)
    if registered is None or version is None:
        return False
    current = registered.version_of(object_key)
    return current is not None and hmac.compare_digest(str(current).encode(), version.encode())


def action_page_url(check: ActionLinkCheck) -> str:
    """Where a usable link leads: its action page, told the version the link was issued for."""
    if check.action_url is None or check.claims is None:
        raise ValueError("only a usable link has an action page")
    separator = "&" if "?" in check.action_url else "?"
    query = urlencode({ACTION_VERSION_PARAM: check.claims.version})
    return f"{check.action_url}{separator}{query}"


def _check_email_bound(
    purpose: ActionPurpose, claims: engine.ActionClaims, now: float
) -> ActionLinkCheck:
    version = purpose.version_of(claims.object_key)
    address = purpose.address_of(claims.object_key)
    refusal = engine.action_link_refusal(
        claims,
        now=now,
        current_version=None if version is None else str(version),
        recipient=engine.email_recipient(address) if address else "",
    )
    if (
        refusal is None
        and ActionLinkUse.objects.filter(
            nonce_digest=engine.action_nonce_digest(claims.nonce)
        ).exists()
    ):
        refusal = engine.USED
    return ActionLinkCheck(
        refusal, claims, None, purpose.url_of(claims.object_key), email_bound=True
    )


def _check_claims(claims: engine.ActionClaims, now: float) -> ActionLinkCheck:
    purpose = _ACTION_PURPOSES.get(claims.purpose)
    if purpose is not None and purpose.email_bound:
        return _check_email_bound(purpose, claims, now)
    user = _recipient(claims.recipient)
    if purpose is None:
        return ActionLinkCheck(engine.UNKNOWN_PURPOSE, claims, user)
    version = purpose.version_of(claims.object_key)
    refusal = engine.action_link_refusal(
        claims,
        now=now,
        current_version=None if version is None else str(version),
        current_generation=None if user is None else _current_generation(claims, user),
        current_stamp=None if user is None else _password_stamp(user),
    )
    if refusal is None and (user is None or not purpose.may_act(claims.object_key, user)):
        refusal = engine.WRONG_RECIPIENT
    if refusal is None and user is not None and not user.is_active:
        refusal = engine.INACTIVE
    if (
        refusal is None
        and purpose.session_free
        and ActionLinkUse.objects.filter(
            nonce_digest=engine.action_nonce_digest(claims.nonce)
        ).exists()
    ):
        refusal = engine.USED
    return ActionLinkCheck(
        refusal,
        claims,
        user,
        purpose.url_of(claims.object_key),
        session_free=purpose.session_free,
    )


def check_action_token(token: str, *, now: float | None = None) -> ActionLinkCheck:
    """Check a token without using it: signature, purpose, expiry, version, revocation and
    recipient.

    Read-only, so safe for GET and HEAD. Single use is checked only when the token is redeemed,
    except for email-bound and session-free links (CORE.33), which check it here: their use is
    spent by the owning app.
    """
    try:
        if len(token) > _ACTION_TOKEN_MAX_LENGTH:
            raise signing.BadSignature("token too long")
        payload = signing.loads(token, salt=ACTION_LINK_SALT)
    except signing.BadSignature:
        return ActionLinkCheck(engine.BAD_SIGNATURE)
    claims = engine.action_claims_from_payload(payload)
    if claims is None:
        return ActionLinkCheck(engine.BAD_SIGNATURE)
    return _check_claims(claims, time.time() if now is None else now)


def _link_snapshot(claims: engine.ActionClaims) -> dict[str, str]:
    return {"purpose": claims.purpose, "object": claims.object_key, "version": claims.version}


def _audit_refused_link(check: ActionLinkCheck, ctx: AuditContext) -> None:
    """Audit a refusal against the recipient's account, or against nobody for an email-bound
    link (VEN.24: signed by us, for a known object). With no account (a bad signature, a
    recipient that does not exist) there is nothing to attach it to and anyone can send one, so
    it is only logged, with the reason and never the token."""
    email_bound = check.email_bound and check.claims is not None
    if check.user is None and not email_bound:
        _log.info("action link refused: %s", check.refusal, extra={"reason": check.refusal})
        return
    after: dict[str, str] = {"reason": check.refusal or ""}
    if check.claims is not None:
        after |= {"purpose": check.claims.purpose, "object": check.claims.object_key}
    key = str(check.user.public_id) if check.user is not None else UNKNOWN_ACCOUNT
    record(ctx, ACTION_LINK_REFUSED, USER_MODEL, key, None, after)


def audit_refused_action_link(check: ActionLinkCheck, ctx: AuditContext) -> None:
    """Audit a refused link (reason, purpose, object; never the token) for owners of
    session-free purposes (CORE.33)."""
    _audit_refused_link(check, ctx)


def _spend(check: ActionLinkCheck, ctx: AuditContext) -> ActionLinkCheck:
    """Record the single sign-in use with a unique insert: of two concurrent POSTs one wins."""
    claims, user = check.claims, check.user
    if claims is None or user is None:  # never for a valid check; refuse rather than assume
        return replace(check, refusal=engine.WRONG_RECIPIENT)
    try:
        with transaction.atomic():
            ActionLinkUse.objects.create(
                nonce_digest=engine.action_nonce_digest(claims.nonce),
                purpose=claims.purpose,
                object_key=claims.object_key,
                user=user,
            )
            snapshot = _link_snapshot(claims)
            record(ctx, ACTION_LINK_SIGNED_IN, USER_MODEL, str(user.public_id), None, snapshot)
    except IntegrityError:
        return replace(check, refusal=engine.USED)
    return check


def is_privileged(user: User) -> bool:
    """Whether `user` holds staff or superuser status, a group or a direct permission.

    Platform staff hold their powers through a role group (spec 02, Q-34), so `is_staff`
    alone does not tell.
    """
    return bool(
        user.is_staff or user.is_superuser or user.groups.exists() or user.user_permissions.exists()
    )


def redeem_action_token(
    token: str, *, session_user: User | None, ctx: AuditContext, now: float | None = None
) -> ActionLinkCheck:
    """The Continue POST: check the token and, without a session, spend its sign-in use.

    - Signed in as the recipient: nothing is spent, the user goes on to the action page.
    - Signed in as someone else: refused.
    - No session: the single use is recorded (`ActionLinkUse`) and audited; the caller then
      signs the recipient in, without MFA: the action page asks for the step-up.
    - No session and no confirmed second factor: refused, nothing spent. The first factor can
      be enrolled without other proof (CORE.4), so a passwordless sign-in would let whoever
      holds only the mailbox bind their own authenticator, pass the step-up and approve.
    - No session and a privileged recipient (staff, superuser, a group or a direct permission):
      refused, nothing spent. Staff sign in with their password and MFA, then continue (lane-a
      decision on the CORE.15 review).
    - An email-bound link (VEN.24): nothing is spent and nobody is signed in; the caller opens
      it in the session (`open_email_bound_link`) for the action page, which decides.

    Every refusal against a known account is audited (reason, purpose and object; never the
    token); the others are only logged. The caller sends a refused visitor to the normal login,
    then on to `action_url` when it is known.
    """
    check = check_action_token(token, now=now)
    registered = _ACTION_PURPOSES.get(check.claims.purpose) if check.claims else None
    if check.refusal is None and registered is not None and registered.session_free:
        check = replace(check, refusal=engine.NO_SIGN_IN)  # CORE.33: it never signs anyone in
    elif check.refusal is None and not check.email_bound:
        recipient = check.user
        if session_user is None and recipient is not None and is_privileged(recipient):
            check = replace(check, refusal=engine.STAFF_RECIPIENT)
        elif session_user is None and (recipient is None or not has_second_factor(recipient)):
            check = replace(check, refusal=engine.NO_SECOND_FACTOR)
        elif session_user is None:
            check = _spend(check, ctx)
        elif check.user is None or session_user.pk != check.user.pk:
            check = replace(check, refusal=engine.WRONG_RECIPIENT)
    if check.refusal is not None:
        _audit_refused_link(check, ctx)
    return check


def _session_slot(purpose: str, object_key: str) -> str:
    return f"{purpose}:{object_key}"


def open_email_bound_link(
    session: SessionBase, check: ActionLinkCheck, *, ctx: AuditContext
) -> None:
    """Keep a valid email-bound link's claims in `session` for its action page (VEN.24).

    The session holds the verified claims, never the token: they cannot be replayed as a link.
    The opening is audited (`ACTION_LINK_OPENED`: purpose, object and version, never the token;
    nobody is signed in, so the target is the unknown account).
    """
    if check.refusal is not None or not check.email_bound or check.claims is None:
        raise ValueError("only a valid email-bound link can be opened")
    snapshot = _link_snapshot(check.claims)
    record(ctx, ACTION_LINK_OPENED, USER_MODEL, UNKNOWN_ACCOUNT, None, snapshot)
    opened = dict(session.get(ACTION_LINK_SESSION_KEY) or {})
    slot = _session_slot(check.claims.purpose, check.claims.object_key)
    opened[slot] = engine.action_claims_payload(check.claims)
    session[ACTION_LINK_SESSION_KEY] = opened


def email_bound_link(
    session: SessionBase, purpose: str, object_key: str, *, now: float | None = None
) -> ActionLinkCheck:
    """The email-bound link opened in `session` for `object_key`, checked again now.

    `refusal` is `engine.NOT_OPENED` when the session holds none; otherwise the same checks as
    the link itself (expiry, version, address of record, single use). Read-only.
    """
    opened = session.get(ACTION_LINK_SESSION_KEY) or {}
    payload = opened.get(_session_slot(purpose, object_key)) if isinstance(opened, dict) else None
    claims = engine.action_claims_from_payload(payload)
    registered = _ACTION_PURPOSES.get(purpose)
    if claims is None or registered is None or not registered.email_bound:
        return ActionLinkCheck(engine.NOT_OPENED, email_bound=True)
    if claims.purpose != purpose or claims.object_key != object_key:
        return ActionLinkCheck(engine.NOT_OPENED, email_bound=True)
    return _check_email_bound(registered, claims, time.time() if now is None else now)


def forget_email_bound_link(session: SessionBase, purpose: str, object_key: str) -> None:
    """Drop the link opened in `session` for `object_key`, if any."""
    opened = dict(session.get(ACTION_LINK_SESSION_KEY) or {})
    if opened.pop(_session_slot(purpose, object_key), None) is not None:
        session[ACTION_LINK_SESSION_KEY] = opened


class ActionLinkSpent(Exception):
    """The email-bound link was already used, or is no longer valid."""


def spend_email_bound_link(check: ActionLinkCheck, user: User, *, ctx: AuditContext) -> None:
    """Spend the single use of a valid email-bound link for `user`, the account its action
    created (VEN.24), in the caller's transaction; audited without the token.

    Raises `ActionLinkSpent` when the check is not valid or a concurrent request spent it first.
    """
    claims = check.claims
    if check.refusal is not None or not check.email_bound or claims is None:
        raise ActionLinkSpent(check.refusal or "not an email-bound link")
    try:
        with transaction.atomic():
            ActionLinkUse.objects.create(
                nonce_digest=engine.action_nonce_digest(claims.nonce),
                purpose=claims.purpose,
                object_key=claims.object_key,
                user=user,
            )
    except IntegrityError:
        raise ActionLinkSpent(engine.USED) from None
    snapshot = _link_snapshot(claims)
    record(ctx, ACTION_LINK_USED, ACTION_LINK_MODEL, claims.object_key, None, snapshot)


def spend_session_free_link(check: ActionLinkCheck, *, ctx: AuditContext) -> None:
    """Spend the single use of a valid session-free link (CORE.33) for its recipient, in the
    caller's transaction; audited without the token.

    Raises `ActionLinkSpent` when the check is not valid or a concurrent request spent it first.
    """
    claims, user = check.claims, check.user
    registered = _ACTION_PURPOSES.get(claims.purpose) if claims else None
    if check.refusal is not None or claims is None or user is None:
        raise ActionLinkSpent(check.refusal or "not a usable link")
    if registered is None or not registered.session_free:
        raise ActionLinkSpent(engine.UNKNOWN_PURPOSE)
    try:
        with transaction.atomic():
            ActionLinkUse.objects.create(
                nonce_digest=engine.action_nonce_digest(claims.nonce),
                purpose=claims.purpose,
                object_key=claims.object_key,
                user=user,
            )
    except IntegrityError:
        raise ActionLinkSpent(engine.USED) from None
    record(
        ctx, ACTION_LINK_USED, ACTION_LINK_MODEL, claims.object_key, None, _link_snapshot(claims)
    )


def action_link_retry_after(ip: str | None) -> dt.timedelta:
    """Count one Continue POST from `ip`; zero when allowed, else the wait (Retry-After)."""
    return consume_rate_limit(
        f"action-link:ip:{ip_bucket(ip) or 'unknown'}",
        limit=settings.ACTION_LINK_RATE_LIMIT,
        window=ACTION_LINK_RATE_WINDOW,
    )


def send_action_link_email(
    *,
    purpose: str,
    object_key: str,
    version: object,
    template_key: str,
    context: Mapping[str, Any],
    ctx: AuditContext,
    recipient: User | None = None,
    language: str | None = None,
    expires_in: int | None = None,
    idempotency_key: str | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Email a secure action link through the ARC.16 outbox.

    A user-bound link goes to `recipient`, in their language. An email-bound link (VEN.24) goes
    only to the address its purpose names for the object (`email_of`), in `language` (default:
    the site language); the caller never chooses the address.

    The template gets `action_url` (absolute, on `settings.SITE_BASE_URL`) and
    `action_link_expires_at` on top of `context`. A user-bound link revokes the ones emailed
    before for the same purpose, object and recipient (not on a dry run). The outbox stores the
    context encrypted; the audit entry names the purpose, object, version and generation, never
    the token or the address.

    The revocation commits only together with the queued email: a retry with an
    `idempotency_key` already used queues nothing and keeps the link delivered before, and an
    error from the outbox rolls the new generation back.
    """
    with transaction.atomic():
        token, claims = _issue_action_claims(
            purpose=purpose,
            object_key=object_key,
            recipient=recipient,
            version=version,
            expires_in=expires_in,
            now=None,
            dry_run=dry_run,
        )
        if recipient is not None:
            address, mail_language = recipient.email, recipient.preferred_language
            audit_model, audit_key = USER_MODEL, str(recipient.public_id)
        else:
            address = _ACTION_PURPOSES[purpose].address_of(object_key)
            mail_language = language or settings.LANGUAGE_CODE
            audit_model, audit_key = ACTION_LINK_MODEL, object_key
        registered = _ACTION_PURPOSES[purpose]
        path = registered.link_path(token) if registered.link_path else action_link_path(token)
        values = {
            **context,
            "action_url": settings.SITE_BASE_URL.rstrip("/") + path,
            "action_link_expires_at": dt.datetime.fromtimestamp(claims.expires_at, tz=dt.UTC),
        }
        changes = enqueue_email(
            recipient=address,
            template_key=template_key,
            language=mail_language,
            context=values,
            idempotency_key=idempotency_key,
            dry_run=dry_run,
        )
        if not dry_run and changes.is_empty:
            transaction.set_rollback(True)  # nothing queued: keep the delivered link usable
        elif not dry_run:
            snapshot = _link_snapshot(claims)
            if recipient is not None:  # email-bound links have no issue generation
                snapshot["generation"] = str(claims.generation)
            record(ctx, ACTION_LINK_SENT, audit_model, audit_key, None, snapshot)
    return changes


# --- Sessions (CORE.24, spec 02 §Session lifetimes and control)
#
# Sessions stay in Django's database backend; `UserSession` indexes them per user. Ending a
# session deletes its row from the session table, so the next request with that cookie is
# anonymous at once. API keys and signed action links are not sessions: nothing here touches
# them.

SESSIONS_ENDED = "accounts.sessions.ended"  # one user's sessions (self-service, a change, Support)
ALL_SESSIONS_ENDED = "accounts.sessions.ended_all"  # the platform owner's panic button
SESSION_MODEL = "sessions.session"
SUPPORT_SESSION_PERMISSIONS = ("manager.platform_support", "core.platform_owner")
PANIC_PERMISSION = "core.platform_owner"
PANIC_ALERT = "accounts:sessions_ended_all"
REASON_MAX = 500

# The session of the request being served, set by `SessionIndexMiddleware`. A change a user makes
# to their own account keeps it (`end_sessions_after_change`); outside a request it is None.
_current_session: ContextVar[SessionBase | None] = ContextVar("current_session", default=None)


def bind_current_session(session: SessionBase | None) -> Token[SessionBase | None]:
    return _current_session.set(session)


def unbind_current_session(token: Token[SessionBase | None]) -> None:
    _current_session.reset(token)


def _live_keys() -> Any:
    return Session.objects.filter(expire_date__gt=timezone.now()).values("session_key")


def user_sessions(user: User) -> list[UserSession]:
    """The live sessions of `user`, most recently used first."""
    return list(
        UserSession.objects.filter(user=user, session_key__in=_live_keys()).order_by(
            "-last_seen", "-id"
        )
    )


def current_session_key() -> str | None:
    session = _current_session.get()
    return session.session_key if session is not None else None


def _delete_sessions(keys: list[str]) -> None:
    Session.objects.filter(session_key__in=keys).delete()
    UserSession.objects.filter(session_key__in=keys).delete()
    # The request's own session was ended: empty it, so the response signs the user out
    # cleanly instead of failing to save a deleted session.
    session = _current_session.get()
    if session is not None and session.session_key in keys:
        session.flush()


def end_sessions(
    user: User,
    *,
    keep_session_key: str | None = None,
    reason: str,
    ctx: AuditContext,
    dry_run: bool = False,
    only: str | None = None,
    note: str = "",
) -> ChangeSet:
    """End the live sessions of `user` but `keep_session_key`; with `only` (the public id of one
    of them), just that one.

    Ending all but one also moves the user's session generation, so a session the index never
    saw (an old worker, a rolled-back index row) is flushed on its next request; the kept
    session gets the new generation. Ending one session (`only`) deletes just that one.

    One audit entry with the count, the generation, the reason (a short code: `password`,
    `mfa_reset`, `others`, `support`...) and Support's `note`. Ending one session that is not
    there is a no-op with no entry. API keys and signed links are not sessions and stay valid.
    """
    rows = [row for row in user_sessions(user) if row.session_key != keep_session_key]
    if only is not None:
        rows = [row for row in rows if str(row.public_id) == only]
    changeset = ChangeSet()
    before: dict[str, Any] = {"sessions": len(rows)}
    after: dict[str, Any] = {"sessions": 0, "reason": reason, "kept": bool(keep_session_key)}
    if only is not None:
        after["session"] = only
    else:
        generation = _generation_of(user)
        before["generation"], after["generation"] = generation, generation + 1
    if note:
        after["note"] = note
    if rows or only is None:
        changeset.update(USER_MODEL, str(user.public_id), before, after)
    keys = [row.session_key for row in rows]

    def apply() -> None:
        _delete_sessions(keys)
        if only is None:
            User.objects.filter(pk=user.pk).update(session_generation=F("session_generation") + 1)
            user.session_generation = _generation_of(user)
            _carry_generation(keep_session_key, user.session_generation)

    return run_mutation(changeset, apply, ctx=ctx, action=SESSIONS_ENDED, dry_run=dry_run)


def _generation_of(user: User) -> int:
    found = User.objects.filter(pk=user.pk).values_list("session_generation", flat=True).first()
    return found or 0


def _carry_generation(keep_session_key: str | None, generation: int) -> None:
    """Give the kept session the user's new generation, so it stays signed in."""
    if not keep_session_key:
        return
    current = _current_session.get()
    if current is not None and current.session_key == keep_session_key:
        current[SESSION_GENERATION_KEY] = generation  # saved with this request's response
        return
    store = SessionStore(keep_session_key)
    if not store.exists(keep_session_key):
        return
    store.load()
    store[SESSION_GENERATION_KEY] = generation
    store.save()


def end_sessions_after_change(
    user: User, *, reason: str, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """End the other sessions of `user` after a change to their credentials or access.

    A change the user made to their own account in this request keeps this request's session; a
    change by anyone else (staff, a vendor owner, a command) keeps none. Call it in the
    transaction of the change.
    """
    session = _current_session.get()
    keep = None
    if (
        session is not None
        and ctx.actor_id is not None
        and ctx.actor_id == user.pk
        and str(session.get(SESSION_KEY, "")) == str(user.pk)
    ):
        keep = session.session_key
    return end_sessions(user, keep_session_key=keep, reason=reason, ctx=ctx, dry_run=dry_run)


def clean_reason(reason: str) -> str:
    """A required free-text reason on one line, at most `REASON_MAX` characters."""
    text = " ".join(reason.split())
    if not text:
        raise ValidationError("A reason is required.")
    if len(text) > REASON_MAX:
        raise ValidationError(f"The reason is longer than {REASON_MAX} characters.")
    return text


def may_end_user_sessions(actor: User) -> bool:
    """Support and the platform owner (the role permissions, a superuser passes)."""
    return bool(
        actor.is_active
        and (actor.is_superuser or holds_permission(actor, *SUPPORT_SESSION_PERMISSIONS))
    )


def support_end_sessions(
    target: User, *, actor: User, reason: str, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Support ends every session of `target` ("End this user's sessions", CORE.24).

    The actor must be active and hold the Support role permission or the platform owner one (a
    superuser passes). The reason is required and kept in the audit entry. No session is kept,
    not even the actor's own when the target is the actor. API keys are not touched.
    """
    if not may_end_user_sessions(actor):
        raise PermissionDenied
    note = clean_reason(reason)
    audit = replace(user_context(actor, ctx.ip), request_id=ctx.request_id)
    return end_sessions(target, reason="support", note=note, ctx=audit, dry_run=dry_run)


def may_end_all_sessions(actor: AbstractBaseUser | AnonymousUser) -> bool:
    """The platform owner only: the permission, never `has_perm` (a bare superuser is refused)."""
    return bool(actor.is_active and holds_permission(actor, PANIC_PERMISSION))


def end_all_sessions(
    *, actor: User, keep_session_key: str | None, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """The panic button (CORE.24): end every session of every user but `keep_session_key`.

    Platform owner only. Audited with the count, and an alert email goes to the platform staff
    through the OPS.2 alert path. API keys and signed links are not sessions and stay valid.
    """
    if not may_end_all_sessions(actor):
        raise PermissionDenied
    keep = keep_session_key or ""
    count = Session.objects.exclude(session_key=keep).filter(expire_date__gt=timezone.now()).count()
    changeset = ChangeSet()
    changeset.update(
        SESSION_MODEL,
        "all",
        {"sessions": count},
        {"sessions": 0, "kept": bool(keep_session_key)},
    )
    if dry_run:
        return changeset
    audit = replace(user_context(actor, ctx.ip), request_id=ctx.request_id)

    def apply() -> None:
        Session.objects.exclude(session_key=keep).delete()
        UserSession.objects.exclude(session_key=keep).delete()
        # Sessions out of the index or written back by an old worker end on their next request.
        User.objects.update(session_generation=F("session_generation") + 1)
        _carry_generation(keep_session_key, _generation_of(actor))

    run_mutation(changeset, apply, ctx=audit, action=ALL_SESSIONS_ENDED, dry_run=False)
    raise_alert(
        Alert(
            PANIC_ALERT,
            "The platform owner ended every session",
            {"sessions": str(count), "actor": str(actor.public_id)},
        ),
        dedup=f":{uuid.uuid4()}",  # every press is mailed, never folded into an earlier one
    )
    return changeset

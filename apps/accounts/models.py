"""Accounts: one user model for customers, vendor members and staff (CORE.1)."""

from typing import Any, ClassVar

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_otp.models import Device, ThrottlingMixin

from apps.core.fields import LanguageField
from apps.core.i18n import primary_language
from apps.core.models import BaseModel

from . import engine


def normalize_email_address(email: str) -> str:
    """Emails are compared case-insensitively; we store them trimmed and lower-cased."""
    return email.strip().lower()


class UserManager(BaseUserManager["User"]):
    use_in_migrations = True

    def _create(self, email: str, password: str | None, **extra: Any) -> "User":
        if not email or not email.strip():
            raise ValueError("Users must have an email address")
        user = self.model(email=normalize_email_address(email), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra: Any) -> "User":
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create(email, password, **extra)

    def create_superuser(self, email: str, password: str | None = None, **extra: Any) -> "User":
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        if extra["is_staff"] is not True:
            raise ValueError("Superuser must have is_staff=True")
        if extra["is_superuser"] is not True:
            raise ValueError("Superuser must have is_superuser=True")
        return self._create(email, password, **extra)

    def get_by_natural_key(self, username: str | None) -> "User":
        return self.get(email=normalize_email_address(username or ""))


class User(BaseModel, AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(
        max_length=254,
        unique=True,
        help_text=_(
            "The address this person signs in with. It must be unique: two accounts cannot "
            "share it."
        ),
    )
    full_name = models.CharField(_("Full name"), max_length=150, blank=True)
    preferred_language = LanguageField(default=primary_language)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False, help_text="Can log into the staff admin.")
    date_joined = models.DateTimeField(default=timezone.now)
    # CORE.24: copied into each session at login; a session whose copy differs is flushed on its
    # next request, so ending sessions also reaches those the index never saw.
    # db_default: rows inserted by historical models in migration tests (and old workers
    # during a deploy) do not know the column (CORE.24).
    session_generation = models.PositiveIntegerField(default=0, db_default=0, editable=False)
    # CORE.28: when a sign-in found the password in a known breach. Set, the user must choose a
    # new password before any other page; a password change clears it. Never the password or a
    # hash of it. Nullable, so rows inserted without the column (old workers) stay unflagged.
    password_breached_at = models.DateTimeField(null=True, blank=True, editable=False)

    objects: ClassVar[UserManager] = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="accounts_user_email_ci_unique"),
        ]

    def __str__(self) -> str:
        return self.email

    def clean(self) -> None:
        super().clean()
        self.email = normalize_email_address(self.email)


# --- Second factors (CORE.4). Each is a django-otp Device, so a verified session remembers the
# device that verified it (`otp_device_id`) and loses it when the device is deleted.


class PasskeyDevice(BaseModel, Device):  # type: ignore[misc]  # django-otp is untyped
    """A WebAuthn credential (passkey or security key) used as a second factor."""

    credential_id = models.CharField(max_length=1400, unique=True, help_text="base64url")
    public_key = models.BinaryField(help_text="COSE-encoded public key.")
    sign_count = models.PositiveBigIntegerField(default=0)
    transports = models.JSONField(default=list, blank=True)
    aaguid = models.CharField("AAGUID", max_length=36, blank=True)
    backed_up = models.BooleanField(default=False, help_text="Synced passkey (multi-device).")
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "passkey"

    def verify_token(self, token: object) -> bool:
        return False  # passkeys answer a WebAuthn challenge, never a typed token


class RecoveryCodeDevice(BaseModel, ThrottlingMixin, Device):  # type: ignore[misc]
    """A user's set of single-use recovery codes; failed attempts are throttled."""

    class Meta:
        verbose_name = "recovery code set"

    def get_throttle_factor(self) -> int:
        return int(getattr(settings, "MFA_RECOVERY_THROTTLE_FACTOR", 1))

    def verify_token(self, token: object) -> bool:
        """Consume a matching unused code. Callers lock the row (`for_verify`) for concurrency."""
        allowed, _ = self.verify_is_allowed()
        if not allowed or not isinstance(token, str):
            return False
        used = self.codes.filter(
            code_hash=engine.hash_recovery_code(token), used_at__isnull=True
        ).update(used_at=timezone.now())
        if used:
            self.throttle_reset()
        else:
            self.throttle_increment()
        return bool(used)


class RecoveryCode(BaseModel):
    """One recovery code, stored as the SHA-256 of its normalized form; used at most once."""

    device = models.ForeignKey(RecoveryCodeDevice, on_delete=models.CASCADE, related_name="codes")
    code_hash = models.CharField(max_length=64)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["device", "code_hash"], name="accounts_recoverycode_unique_per_device"
            ),
        ]

    def __str__(self) -> str:
        return f"recovery code {'used' if self.used_at else 'unused'} ({self.device_id})"


# --- Secure action links (CORE.15)


class ActionLinkUse(BaseModel):
    """A secure action link whose one sign-in use is spent (single use, race-safe).

    Written by `apps.accounts.services.redeem_action_token` with a plain insert: the unique
    nonce digest makes a second, concurrent redemption fail in the database. Only the SHA-256 of
    the link's random nonce is stored, never the token.
    """

    nonce_digest = models.CharField(max_length=64, unique=True)
    purpose = models.CharField(max_length=100)
    object_key = models.CharField(max_length=200)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="action_link_uses"
    )

    class Meta:
        verbose_name = "used action link"

    def __str__(self) -> str:
        return f"{self.purpose} {self.object_key} (used {self.created_at:%Y-%m-%d %H:%M})"


class ActionLinkIssue(BaseModel):
    """How many secure action links were issued for one purpose, object and recipient.

    Each link carries the generation it was issued at; issuing another bumps it, so only the
    latest link stays usable (a reissue revokes the older ones, spec 02 "Secure action links").
    """

    purpose = models.CharField(max_length=100)
    object_key = models.CharField(max_length=200)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="action_link_issues"
    )
    generation = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "issued action link"
        constraints = [
            models.UniqueConstraint(
                fields=["purpose", "object_key", "user"], name="action_link_issue_unique"
            )
        ]

    def __str__(self) -> str:
        return f"{self.purpose} {self.object_key} (generation {self.generation})"


class ElevationGrant(BaseModel):
    """A "Do it once" authorisation (D-32, CORE.25): one action with one set of parameters.

    Bound to the user and to a hash of the session key (never the key), short-lived and spent
    by one conditional UPDATE (`used_at IS NULL`), so parallel requests cannot both use it.
    """

    session_hash = models.CharField(max_length=64)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="elevation_grants"
    )
    action = models.CharField(max_length=100)
    digest = models.CharField(max_length=64)
    expires_at = models.DateTimeField(db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["session_hash", "action", "digest"])]
        constraints = [
            # At most one unspent grant per session, user, action and parameters: parallel
            # requests replaying one assertion cannot mint two grants.
            models.UniqueConstraint(
                fields=["session_hash", "user", "action", "digest"],
                condition=models.Q(used_at__isnull=True),
                name="accounts_one_open_grant",
            )
        ]

    def __str__(self) -> str:
        return f"{self.action} for {self.user_id} until {self.expires_at:%H:%M:%S}"


class UserSession(BaseModel):
    """One signed-in session of a user, in the per-user session index (CORE.24).

    Sessions stay in Django's database backend; this row only lets the account page list them
    and the services end them per user. It is written on login, follows a rotated key
    (`session_store.SessionStore`), goes with the session and is touched at most every
    `SESSION_TOUCH_SECONDS`. It holds a browser family, an operating system and the network
    prefix, never the raw User-Agent or the full IP address. `public_id` names the session on
    pages; the key never leaves the server.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="session_index"
    )
    session_key = models.CharField(max_length=40, unique=True)
    last_seen = models.DateTimeField()
    browser = models.CharField(max_length=32, blank=True)
    system = models.CharField(max_length=32, blank=True)
    network = models.CharField(max_length=64, blank=True)  # /24 (IPv4) or /48 (IPv6)

    class Meta:
        indexes = [models.Index(fields=["user", "last_seen"])]

    def __str__(self) -> str:
        return f"session of {self.user_id} seen {self.last_seen:%Y-%m-%d %H:%M}"


# --- Account activation and service messages (CORE.19)


class ActivationBatch(BaseModel):
    """A set of accounts without a usable password that get one service message each.

    Prepared by `apps.accounts.activation.prepare_batch`. A batch of at most
    `ACTIVATION_SUPPORT_LIMIT` recipients is approved when it is prepared; a bigger one waits
    for the platform owner (`pending_approval`). Nothing is sent from a batch that is not
    `approved`. The recipient's email is never stored here: it is read from the account when the
    message is queued.
    """

    class Status(models.TextChoices):
        PENDING_APPROVAL = "pending_approval", "Waiting for the platform owner"
        APPROVED = "approved", "Approved"
        CANCELLED = "cancelled", "Cancelled"

    label = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices)
    reminder_after_days = models.PositiveSmallIntegerField(default=7)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "activation batch"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["pending_approval", "approved", "cancelled"]),
                name="accounts_activationbatch_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.label or str(self.public_id)


class ActivationRecipient(BaseModel):
    """One account of an `ActivationBatch` and what was sent to it.

    `kind` is fixed when the batch is prepared: `link` (a CORE.15 password-set link, for
    vendor members and other accounts that reach a management area) or `notice` (an informative
    service email with no link, for migrated customers: D-16 amended, L-11). Whether the holder
    completed the activation is read from the account (a usable password), never stored.
    """

    class Kind(models.TextChoices):
        LINK = "link", "Activation link"
        NOTICE = "notice", "Informative notice, no link"

    class Status(models.TextChoices):
        PENDING = "pending", "Not sent yet"
        SENT = "sent", "Sent"
        SKIPPED = "skipped", "Skipped: no longer eligible or no valid address"
        CANCELLED = "cancelled", "Cancelled with its batch"

    batch = models.ForeignKey(ActivationBatch, on_delete=models.CASCADE, related_name="recipients")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="activation_recipients"
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    sent_at = models.DateTimeField(null=True, blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "activation recipient"
        constraints = [
            models.UniqueConstraint(fields=["batch", "user"], name="accounts_activation_once"),
            models.CheckConstraint(
                condition=models.Q(kind__in=["link", "notice"])
                & models.Q(status__in=["pending", "sent", "skipped", "cancelled"]),
                name="accounts_activationrecipient_values_valid",
            ),
        ]
        indexes = [models.Index(fields=["sent_at"]), models.Index(fields=["reminder_sent_at"])]

    def __str__(self) -> str:
        return f"{self.batch_id}:{self.user_id} ({self.status})"

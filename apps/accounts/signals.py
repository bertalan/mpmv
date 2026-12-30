"""Signal receivers that count and audit login attempts (CORE.5, SEC.4). Connected in
`AccountsConfig.ready`."""

from typing import Any

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.http import HttpRequest

from apps.core.audit import user_context
from apps.core.http import client_ip
from apps.core.i18n import configured_languages

from .activation_self_service import ip_wait, request_activation
from .backends import BREACH_FOUND_ATTR, CAPTCHA_PASSED_ATTR
from .models import User
from .services import (
    mfa_required,
    record_breached_password,
    record_failed_login,
    record_successful_login,
    set_preferred_language,
)
from .session_language import SESSION_LANGUAGE_KEY
from .session_store import SESSION_GENERATION_KEY, index_session, prune_session_index


def count_failed_login(
    sender: Any, credentials: dict[str, Any], request: HttpRequest | None = None, **kwargs: Any
) -> None:
    identifier = credentials.get("username", credentials.get(User.USERNAME_FIELD))
    ip = client_ip(request) if request is not None else None
    record_failed_login(identifier if isinstance(identifier, str) else None, ip)
    if (
        isinstance(identifier, str)
        and identifier
        and request is not None
        and getattr(request, CAPTCHA_PASSED_ATTR, False)
        and not ip_wait("login", ip)
    ):
        # CORE.19: a failed sign-in of a non-activated account sends the activation link. The
        # job runs for every identifier alike and answers nothing, so the login page tells
        # nothing about which accounts exist.
        request_activation(identifier, ip=ip)


def reset_after_login(
    sender: Any, request: HttpRequest | None, user: AbstractBaseUser, **kwargs: Any
) -> None:
    if not isinstance(user, User):
        return
    ip = client_ip(request) if request is not None else None
    record_successful_login(user, ctx=user_context(user, ip))


def seed_language_on_login(
    sender: Any, request: HttpRequest | None, user: AbstractBaseUser, **kwargs: Any
) -> None:
    """The language an anonymous visitor chose before signing in becomes the user's preference,
    but only when the user never chose one: a preference still equal to the default is taken as
    unset (the field always holds a value). A stored choice is never overwritten.

    Known limit: a user who deliberately chose the default language (English) is not told apart
    from one who never chose, so the session choice made just before this login (an explicit,
    recent act) can replace it. A `language_chosen` flag would need a migration; not worth it."""
    session = getattr(request, "session", None)
    chosen = session.get(SESSION_LANGUAGE_KEY) if session is not None else None
    if (
        isinstance(user, User)
        and chosen in configured_languages()
        and chosen != user.preferred_language
        and user.preferred_language == settings.LANGUAGE_CODE
    ):
        set_preferred_language(user, chosen)


def index_session_on_login(
    sender: Any, request: HttpRequest | None, user: AbstractBaseUser, **kwargs: Any
) -> None:
    """CORE.24: the new session joins the user's session index (the key is final by now: Django
    rotated it before sending the signal), and rows of sessions that are gone are dropped."""
    session = getattr(request, "session", None)
    if request is None or session is None or not isinstance(user, User):
        return
    prune_session_index(user)
    # Read from the database: the instance passed to `login` may predate an ended-sessions bump.
    generation = User.objects.filter(pk=user.pk).values_list("session_generation", flat=True)
    session[SESSION_GENERATION_KEY] = generation.first() or 0
    index_session(
        user, session, user_agent=request.headers.get("user-agent"), ip=client_ip(request)
    )


def flag_breached_on_login(
    sender: Any, request: HttpRequest | None, user: AbstractBaseUser, **kwargs: Any
) -> None:
    """CORE.28: the sign-in's password was found in a breach (`backends.BreachCheckBackend`):
    flag the account, audit it and, for a role that must use MFA, tell the platform staff."""
    if not isinstance(user, User) or not getattr(user, BREACH_FOUND_ATTR, False):
        return
    setattr(user, BREACH_FOUND_ATTR, False)
    ip = client_ip(request) if request is not None else None
    record_breached_password(user, privileged=mfa_required(user), ctx=user_context(user, ip))

"""View decorators for account flows: registration protection (CORE.5), MFA exemption and
step-up (CORE.4)."""

import functools
import math
from collections.abc import Callable
from typing import Any, Concatenate
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseRedirect,
    JsonResponse,
)
from django.shortcuts import render, resolve_url
from django.urls import reverse
from django.utils.translation import gettext, gettext_noop

from apps.core import session_policy
from apps.core.http import client_ip

from . import levels
from .captcha import captcha_passes
from .http import replay_url, return_url, wants_json
from .mfa_session import is_recently_passkey_verified, is_recently_verified
from .services import has_second_factor, record_registration_attempt, registration_retry_after

TOO_MANY_ATTEMPTS = gettext_noop("Too many attempts. Please try again later.")
VERIFICATION_FAILED = gettext_noop("The verification failed. Please reload the page and try again.")


def protect_registration[**P](
    view: Callable[Concatenate[HttpRequest, P], HttpResponse],
) -> Callable[Concatenate[HttpRequest, P], HttpResponse]:
    """Rate limit registration POSTs per IP (429 + Retry-After) and require the captcha.

    GET requests (showing the form) are never limited. Messages are generic: they say
    nothing about which accounts exist.
    """

    @functools.wraps(view)
    def wrapped(request: HttpRequest, /, *args: P.args, **kwargs: P.kwargs) -> HttpResponse:
        if request.method != "POST":
            return view(request, *args, **kwargs)
        ip = client_ip(request)
        wait = registration_retry_after(ip)
        if wait:
            return HttpResponse(
                gettext(TOO_MANY_ATTEMPTS),
                status=429,
                headers={"Retry-After": str(math.ceil(wait.total_seconds()))},
            )
        record_registration_attempt(ip)
        if not captcha_passes(request):
            return HttpResponseBadRequest(gettext(VERIFICATION_FAILED))
        return view(request, *args, **kwargs)

    return wrapped


MFA_EXEMPT_ATTR = "mfa_exempt"

type View[**P] = Callable[Concatenate[HttpRequest, P], HttpResponse]


def mfa_exempt[**P](view: View[P]) -> View[P]:
    """Let a signed-in user reach this view before verifying the second factor."""
    setattr(view, MFA_EXEMPT_ATTR, True)
    return view


def mfa_redirect(request: HttpRequest, name: str, next_url: str | None = None) -> HttpResponse:
    """Send the user to an MFA page (or answer 403 to JSON clients), keeping `next`.

    Without `next_url`, a GET comes back to itself and a POST to a safe same-origin Referer
    (see `return_url`), never to the POST endpoint.
    """
    if wants_json(request):
        return JsonResponse({"error": "mfa_required", "url": reverse(name)}, status=403)
    query = urlencode({"next": next_url if next_url is not None else return_url(request)})
    return HttpResponseRedirect(f"{reverse(name)}?{query}")


def step_up_required[**P](max_age: int | None = None) -> Callable[[View[P]], View[P]]:
    """Require a second-factor verification at most `max_age` seconds old.

    The default comes from `settings.MFA_STEP_UP_MAX_AGE`. Use it on sensitive views (IBAN,
    payouts, rates, data exports; spec 02 §2.2). Users without a factor are sent to enrolment.
    """

    def decorator(view: View[P]) -> View[P]:
        @functools.wraps(view)
        def wrapped(request: HttpRequest, /, *args: P.args, **kwargs: P.kwargs) -> HttpResponse:
            user = request.user
            if not user.is_authenticated:
                return redirect_to_login(
                    request.get_full_path(), resolve_url(settings.MFA_LOGIN_URL)
                )
            if not is_recently_verified(request, max_age):
                target = "mfa:verify" if has_second_factor(user) else "mfa:setup"
                return mfa_redirect(request, target)
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


type ShopOf = Callable[[HttpRequest], object | None]


def _prompt(
    request: HttpRequest, action: str, group: int, digest: str, shop: object | None
) -> HttpResponse:
    """The refusal of a sensitive action when no passkey window covers it (D-32), with the way
    on. A vendor owner is offered both ways for their own shop's owner actions only; the offer is
    kept in the session, and the passkey endpoints accept a vendor owner only for it."""
    outcome = "window_required"
    scope = levels.shop_key(shop) if shop is not None else ""
    levels.record_prompt(request, action, group, outcome, shop=scope)
    staff = levels.may_elevate(request.user)
    can_elevate = levels.may_confirm(request.user, action, shop)
    shop_window = can_elevate and not staff
    if shop_window:
        assert shop is not None  # noqa: S101  # may_confirm needs it for a non-elevator
        levels.offer_shop_confirmation(request, action, digest, shop)
    if wants_json(request):
        return JsonResponse(
            {"error": "passkey_window_required", "action": action, "digest": digest}, status=403
        )
    replay = [
        (key, value)
        for key in request.POST
        if key != "csrfmiddlewaretoken"
        for value in request.POST.getlist(key)
    ]
    return render(
        request,
        "accounts/levels/prompt.html",
        {
            "action": action,
            "group": group,
            "digest": digest,
            "can_elevate": can_elevate,
            "can_do_once": can_elevate,
            "shop_window": shop_window,
            "has_passkey": levels.has_passkey(request.user),
            "replay_method": request.method,
            "replay_url": replay_url(request),
            "replay_fields": replay,
        },
        status=403,
    )


def requires_level[**P](action: str, *, shop: ShopOf | None = None) -> Callable[[View[P]], View[P]]:
    """Gate a view by the session level its `action` needs (D-32, CORE.25).

    The group of `action` comes from the `PlatformOperator` configuration, per request:

    1. everyday: runs in any session;
    2. sensitive: a passkey once, or an open passkey window. With no window the user gets a
       prompt with "Do it once" (a fresh passkey authorises this action with these parameters,
       once, about 2 minutes) or "Open passkey window";
    3. critical: a passkey verification no older than `MFA_STEP_UP_MAX_AGE` each time (a code
       does not count), even with the window open. With no window it can also be done once, each
       time with a fresh passkey assertion with user verification made for that grant (never one
       from an earlier login or an earlier window).

    `shop` returns the shop the request acts on (shop-space views): it binds a "Do it once" to
    that shop and lets its owner confirm an action of `levels.SHOP_OWNER_ACTIONS` there, once or
    with a window scoped to that shop (D-32 amendment 2026-11-14), ownership re-checked each time.

    Stack it with `step_up_required` where the view must also confirm a recent second factor.
    """
    levels.REGISTERED_ACTIONS.add(action)

    def decorator(view: View[P]) -> View[P]:
        @functools.wraps(view)
        def wrapped(request: HttpRequest, /, *args: P.args, **kwargs: P.kwargs) -> HttpResponse:
            if not request.user.is_authenticated:
                return redirect_to_login(
                    request.get_full_path(), resolve_url(settings.MFA_LOGIN_URL)
                )
            group = levels.policy().group_of(action)
            if group == session_policy.GROUP_EVERYDAY:
                return view(request, *args, **kwargs)
            target = shop(request) if shop is not None else None
            digest = levels.params_digest(request, shop=target)
            scope = levels.shop_key(target) if target is not None else ""
            if not levels.window_covers(request, action, target):
                # A grant is spent only while the user may still confirm it: `elevate` (with a
                # passkey) for a platform action, ownership of the shop (or `elevate`) for a shop
                # action; its digest names the shop, so it never fits another one.
                rechecked = levels.may_confirm(request.user, action, target)
                if rechecked and levels.consume_single(request, action, digest, shop=scope):
                    return view(request, *args, **kwargs)
                return _prompt(request, action, group, digest, target)
            if group == session_policy.GROUP_CRITICAL and not is_recently_passkey_verified(request):
                levels.record_prompt(request, action, group, "passkey_required", shop=scope)
                if wants_json(request):
                    return JsonResponse({"error": "passkey_required", "action": action}, status=403)
                query = urlencode({"next": request.get_full_path(), "factor": "passkey"})
                return HttpResponseRedirect(f"{reverse('mfa:verify')}?{query}")
            return view(request, *args, **kwargs)

        wrapped.session_action = action  # type: ignore[attr-defined]  # the sweep reads it
        return wrapped

    return decorator


def requires_level_method(
    action: str, *, shop: Callable[[Any, HttpRequest], object | None] | None = None
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """`requires_level` for a view method (`post(self, request, ...)`): the method itself carries
    `session_action`, so a subclass that overrides it without the gate fails the sweep. `shop`
    takes the view and the request."""

    def decorator(method: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(method)
        def wrapped(self: Any, request: HttpRequest, /, *args: Any, **kwargs: Any) -> Any:
            bound = functools.partial(method, self)
            shop_of: ShopOf | None = None
            if shop is not None:
                shop_of = functools.partial(shop, self)
            return requires_level(action, shop=shop_of)(bound)(request, *args, **kwargs)

        wrapped.session_action = action  # type: ignore[attr-defined]
        return wrapped

    return decorator


_ACTION_PASSED = HttpResponse()


def _action_passed(request: HttpRequest) -> HttpResponse:
    return _ACTION_PASSED


def level_gated_action[**A](action: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Gate a Django admin action (`modeladmin, request, queryset`) by `requires_level(action)`.

    The check runs on the request when the action runs, whatever `action` values the POST
    carries; when the level is not met the action's response (the prompt or the redirect) is
    returned and nothing changes.
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(func)
        def guarded(modeladmin: Any, request: HttpRequest, queryset: Any) -> Any:
            refused = requires_level(action)(_action_passed)(request)
            if refused is not _ACTION_PASSED:
                return refused
            return func(modeladmin, request, queryset)

        return guarded

    return decorator

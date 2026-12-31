"""The self-service activation pages (CORE.19, 2/4). Thin adapters over `activation_self_service`.

Same shape as the password reset pages (CORE.33): the request page answers every address alike
(and 429 with `Retry-After` over the per-IP limit); the emailed link is a GET that spends nothing
and moves the token into the session behind a token-free redirect; the set page checks the link
before the form, ends every session, spends the link once and never signs anyone in; every
refusal is the same page. Every response is never cached or indexed; pages whose URL holds the
token send `Referrer-Policy: no-referrer`, the form pages `same-origin`.
"""

import math
from typing import Any

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.translation import gettext, gettext_noop
from django.views.decorators.http import require_http_methods

from apps.core.audit import AuditContext
from apps.core.http import client_ip
from apps.core.i18n import language_switch_home
from apps.core.models import AuditLog
from apps.core.public_forms import Protection, public_form

from . import activation_self_service as selfserve
from .captcha import captcha_passes
from .decorators import mfa_exempt
from .password_reset_forms import ResetRequestForm, ResetSetForm

SESSION_KEY = "activation_token"
TOO_MANY_ATTEMPTS = gettext_noop("Too many attempts. Please try again later.")
VERIFICATION_FAILED = gettext_noop("We could not verify that you are human. Please try again.")
ACTIVATED = gettext_noop("Your password is set. Sign in with it.")
NO_REFERRER = "no-referrer"
FORM_POLICY = "same-origin"  # a POST under `no-referrer` sends `Origin: null` and fails CSRF


def _private(response: HttpResponse, policy: str = FORM_POLICY) -> HttpResponse:
    response["Referrer-Policy"] = policy
    response["X-Robots-Tag"] = "noindex, nofollow"
    add_never_cache_headers(response)
    return response


def _page(
    request: HttpRequest,
    name: str,
    context: dict[str, Any] | None = None,
    status: int = 200,
    policy: str = FORM_POLICY,
) -> HttpResponse:
    page = render(request, f"accounts/activation/{name}.html", context or {}, status=status)
    return _private(page, policy)


def _too_many(wait: Any) -> HttpResponse:
    retry = str(max(1, math.ceil(wait.total_seconds())))
    response = HttpResponse(gettext(TOO_MANY_ATTEMPTS), status=429, headers={"Retry-After": retry})
    return _private(response)


def _invalid(request: HttpRequest) -> HttpResponse:
    """The same page and status whatever made the link unusable."""
    request.session.pop(SESSION_KEY, None)
    return _page(request, "invalid", status=403, policy=NO_REFERRER)


@public_form(
    protection=Protection.CAPTCHA,
    purpose="Ask for an account activation link by email (migrated and imported accounts)",
    task="CORE.19",
    rate_limit="per IP (activation budget and sign-in IP lockout), per address",
    templates=("accounts/activation/request.html",),
)
@mfa_exempt
@require_http_methods(["GET", "POST"])
def request_link(request: HttpRequest) -> HttpResponse:
    form = ResetRequestForm(request.POST or None)
    if request.method == "POST":
        ip = client_ip(request)
        wait = selfserve.ip_wait("request", ip)
        if wait:
            return _too_many(wait)
        if not captcha_passes(request):
            return _private(HttpResponseBadRequest(gettext(VERIFICATION_FAILED)))
        if form.is_valid():
            selfserve.request_activation(form.cleaned_data["email"], ip=ip)
            return _private(HttpResponseRedirect(reverse("account_activation:sent")))
    return _page(request, "request", {"form": form})


@mfa_exempt
@require_http_methods(["GET"])
def sent(request: HttpRequest) -> HttpResponse:
    return _page(request, "sent")


@language_switch_home
@mfa_exempt
@require_http_methods(["GET", "HEAD"])
def open_link(request: HttpRequest, token: str) -> HttpResponse:
    """Where the emailed link opens: read-only, then on to the token-free set page."""
    if selfserve.resolve_link(token) is None:
        return _invalid(request)
    request.session[SESSION_KEY] = token
    return _private(HttpResponseRedirect(reverse("account_activation:set")), NO_REFERRER)


@public_form(
    protection=Protection.SIGNED_TOKEN,
    purpose="Choose the first password behind an emailed activation link",
    task="CORE.19",
    reason="the one-time signed link must have been opened in this session (token in the session)",
    rate_limit="per IP (activation budget and sign-in IP lockout)",
    templates=("accounts/activation/set.html",),
)
@mfa_exempt
@require_http_methods(["GET", "HEAD", "POST"])
def set_password(request: HttpRequest) -> HttpResponse:
    token = request.session.get(SESSION_KEY, "")
    if not token or selfserve.resolve_link(token) is None:
        return _invalid(request)
    ip = client_ip(request)
    if request.method == "POST":
        wait = selfserve.ip_wait("confirm", ip)
        if wait:
            return _too_many(wait)
    form = ResetSetForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ctx = AuditContext(actor_label="anonymous", source=AuditLog.Source.SYSTEM, ip=ip)
        try:
            selfserve.complete_activation(token, form.cleaned_data["new_password1"], ctx=ctx)
        except ValidationError as exc:  # a refused password: the link stays usable
            form.add_error("new_password1", exc)
        except selfserve.InvalidActivationLink:
            return _invalid(request)
        else:
            request.session.flush()  # drops the token and any sign-in; never signs in
            messages.success(request, gettext(ACTIVATED))
            return _private(HttpResponseRedirect(reverse("login")))
    return _page(request, "set", {"form": form})

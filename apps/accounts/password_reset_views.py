"""The customer password reset pages (CORE.33, 2/2). Thin adapters over `password_reset`.

- Request (`reset`): an email, plus the CORE.5 captcha when enabled. It always answers with the
  same neutral "if an account exists, we sent a link" page and enforces the IP wait (429 and
  `Retry-After`, the sign-in IP lockout included).
- The emailed link (`reset_link`, at `password_reset.RESET_LINK_PATH`): a GET that spends nothing
  (a mail scanner may prefetch it). A usable token moves into the session and the browser is sent
  to a token-free URL, so the token stays out of the address bar, history and any Referer.
- Set (`reset_set`): the new password twice. `complete_reset` checks the rules and the breach
  list, ends every session of the user (a signed-in browser's too: the reset passes no actor) and
  spends the link. It never signs anyone in: the user is sent to the sign-in page.
- Link invalid or expired: one page for every refusal reason (expired, used, revoked, unknown,
  staff, no link in the session).

Every response is never cached or indexed; the pages whose URL holds the token carry
`Referrer-Policy: no-referrer` and the form pages `same-origin` (see `FORM_POLICY`). No page
renders the current URL, `next` or the Referer. The token is in the link's path, so the log
redaction covers that route (`mpmv.log_redaction`).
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

from . import password_reset
from .captcha import captcha_passes
from .decorators import mfa_exempt
from .password_reset_forms import ResetRequestForm, ResetSetForm

SESSION_KEY = "password_reset_token"
TOO_MANY_ATTEMPTS = gettext_noop("Too many attempts. Please try again later.")
VERIFICATION_FAILED = gettext_noop("We could not verify that you are human. Please try again.")
RESET_DONE = gettext_noop("Your password is changed. Sign in with the new one.")


# A POST from a page under `no-referrer` carries `Origin: null` and fails the CSRF check, so the
# two form pages (request, set), whose URLs hold no secret, send `same-origin` (no Referer ever
# leaves the site). Every page whose URL holds the token (the link and its refusal page) sends
# `no-referrer`.
NO_REFERRER = "no-referrer"
FORM_POLICY = "same-origin"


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
    page = render(request, f"accounts/password/reset_{name}.html", context or {}, status=status)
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
    purpose="Request a password reset link by email (customers)",
    task="CORE.33",
    rate_limit="per IP (reset budget and sign-in IP lockout), per address",
    templates=("accounts/password/reset_request.html",),
)
@mfa_exempt
@require_http_methods(["GET", "POST"])
def reset(request: HttpRequest) -> HttpResponse:
    form = ResetRequestForm(request.POST or None)
    if request.method == "POST":
        ip = client_ip(request)
        wait = password_reset.request_retry_after(ip)
        if wait:
            return _too_many(wait)
        if not captcha_passes(request):
            return _private(HttpResponseBadRequest(gettext(VERIFICATION_FAILED)))
        if form.is_valid():
            password_reset.request_password_reset(form.cleaned_data["email"], ip=ip)
            return _private(HttpResponseRedirect(reverse("password:reset_sent")))
    return _page(request, "request", {"form": form})


@mfa_exempt
@require_http_methods(["GET"])
def reset_sent(request: HttpRequest) -> HttpResponse:
    return _page(request, "sent")


@language_switch_home
@mfa_exempt
@require_http_methods(["GET", "HEAD"])
def reset_link(request: HttpRequest, token: str) -> HttpResponse:
    """Where the emailed link opens: read-only, then on to the token-free set page."""
    if password_reset.resolve_reset_link(token) is None:
        return _invalid(request)
    request.session[SESSION_KEY] = token
    return _private(HttpResponseRedirect(reverse("password:reset_set")), NO_REFERRER)


@public_form(
    protection=Protection.SIGNED_TOKEN,
    purpose="Choose a new password behind an emailed reset link",
    task="CORE.33",
    reason="the one-time signed link must have been opened in this session (token in the session)",
    rate_limit="per IP (reset budget and sign-in IP lockout)",
    templates=("accounts/password/reset_set.html",),
)
@mfa_exempt
@require_http_methods(["GET", "HEAD", "POST"])
def reset_set(request: HttpRequest) -> HttpResponse:
    token = request.session.get(SESSION_KEY, "")
    if not token or (request.method != "POST" and password_reset.resolve_reset_link(token) is None):
        return _invalid(request)
    ip = client_ip(request)
    if request.method == "POST":
        wait = password_reset.confirm_retry_after(ip)
        if wait:
            return _too_many(wait)
    form = ResetSetForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        # No actor: a reset ends every session of the account, a signed-in browser's too.
        ctx = AuditContext(actor_label="anonymous", source=AuditLog.Source.SYSTEM, ip=ip)
        try:
            password_reset.complete_reset(token, form.cleaned_data["new_password1"], ctx=ctx)
        except ValidationError as exc:  # a refused password: the link stays usable
            form.add_error("new_password1", exc)
        except password_reset.InvalidResetLink:
            return _invalid(request)
        else:
            request.session.flush()  # drops the token and any sign-in; never signs in
            messages.success(request, gettext(RESET_DONE))
            return _private(HttpResponseRedirect(reverse("login")))
    return _page(request, "set", {"form": form})

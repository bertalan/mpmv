"""Shared helpers for the password-reset tests: ask for a link through the page, run the queued
job, read the token from the mail, and open the link."""

import re

from django.test import Client
from django.urls import reverse

from apps.accounts import password_reset as reset
from apps.accounts.models import User
from apps.core.models import OutboxEmail
from apps.core.tasks import list_jobs

JOB = "accounts.send_password_reset"


def run_jobs() -> None:
    for job in list_jobs(JOB):
        reset.deliver_reset_request(**job.task_kwargs)


def link_token(user: User) -> str:
    """Ask for a link through the page, run the queued job, read the token from the mail."""
    Client().post(reverse("account_recovery:reset"), {"email": user.email})
    run_jobs()
    url = OutboxEmail.objects.filter(template_key=reset.RESET_EMAIL_TEMPLATE).last()
    assert url is not None
    match = re.fullmatch(
        r"https?://[^/]+/account/password/reset/([^/]+)/", url.context_data["action_url"]
    )
    assert match
    return match.group(1)


def open_link(client: Client, token: str) -> None:
    response = client.get(reverse("account_recovery:reset_link", args=[token]))
    assert response.status_code == 302

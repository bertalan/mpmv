"""Background jobs of the accounts app (ADR-0004, docs/dev/background-jobs.md)."""

import logging

from apps.core.tasks import NO_RETRY, locked, periodic, task

from .session_store import SessionStore

logger = logging.getLogger(__name__)


@periodic("37 4 * * *")
@locked()
@task("accounts.clear_sessions", retry=NO_RETRY)
def clear_sessions(timestamp: int) -> None:
    """Every night: `clearsessions` (expired rows of the session table) and the session index
    rows left without a live session (CORE.24)."""
    SessionStore.clear_expired()
    logger.info("accounts.clear_sessions done")


@task("accounts.send_password_reset", retry=NO_RETRY)
def send_password_reset(sealed_address: str, ip: str | None) -> None:
    """Behind a reset request (CORE.33): the lookup, the limit, the link and the mail. The
    address is sealed (encrypted), so no plain address sits in the queue."""
    from .password_reset import deliver_reset_request

    deliver_reset_request(sealed_address, ip=ip)


@task("accounts.send_activation_link", retry=NO_RETRY)
def send_activation_link(sealed_address: str, ip: str | None) -> None:
    """Behind a self-service activation request (CORE.19): the lookup, the limit, the link and
    the mail. The address is sealed (encrypted), so no plain address sits in the queue."""
    from .activation_self_service import deliver_activation_request

    deliver_activation_request(sealed_address, ip=ip)

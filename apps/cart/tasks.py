"""Background jobs of the cart app (ADR-0004, docs/dev/background-jobs.md)."""

import logging

from apps.core.tasks import NO_RETRY, locked, periodic, task

from . import services

logger = logging.getLogger(__name__)


@periodic("40 4 * * *")
@locked()
@task("cart.shipping_health_report", retry=NO_RETRY)
def shipping_health_report(timestamp: int) -> None:
    """Every morning: run the seven shipping health checks (SHP.8) and email the report to the
    staff alert address when something is found, once a business day. The cart layer runs it
    because the products check reads the catalog, which `shipping` never imports."""
    report = services.send_shipping_health_report()
    logger.info("cart.shipping_health_report found %d problem(s)", len(report.findings))

"""Swiss small-consignment counter in the Manager platform space (CMP.15): read-only.

The current year's counter (CHF of small consignments to Swiss consumers against the article 20a
threshold), the data it uses and the alerts already sent. Configuration and tax, Finance and the
platform owner read it; other roles and vendor members get 404 (CORE.18). The data is changed
only through the audited `compliance.services.configure_swiss_counter`.
"""

from typing import Any, Final

from django.utils import timezone

from apps.compliance import services
from apps.compliance.models import SwissCounterAlert
from apps.core.validity import NoValidRow

from .views import ManagerView

SECTION: Final = "platform.swiss_counter"  # a row of roles.MATRIX


class SwissCounterView(ManagerView):
    section = SECTION
    template_name = "manager/platform/swiss_counter.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        now = timezone.now()
        try:
            counter = services.swiss_counter(now=now)
            config = services.swiss_counter_config(now)
        except NoValidRow:
            context["missing_data"] = True
            return context
        context.update(
            counter=counter,
            config=config,
            alerts=SwissCounterAlert.objects.filter(year=counter.year).order_by("level"),
        )
        return context

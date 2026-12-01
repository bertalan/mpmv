"""What the Merchant feed left out, per language: the shipping countries skipped (SHP.11) and the
products without a price (SEO.3), so staff can tell why a country or a product is missing.

This builds the feed report of each language (the whole feed is gathered, nothing is cached), so
run it on demand, not in a loop. A Manager card is proposed as SEO.19.
"""

from typing import Any

from django.core.management.base import BaseCommand

from apps.core.i18n import configured_languages
from apps.seo.feed import feed_report


class Command(BaseCommand):
    help = "Count the shipping countries and products the Merchant feed leaves out, per language."

    def handle(self, *args: Any, **options: Any) -> None:
        for language in configured_languages():
            report = feed_report(language)
            self.stdout.write(f"{language}: {len(report.products)} candidates")
            if report.no_tax_table:
                self.stdout.write("  no tax table: no product can be priced")
            self.stdout.write(f"  products without a price: {report.unpriced}")
            skipped = report.skipped_countries()
            if not skipped:
                self.stdout.write("  shipping countries skipped: none")
            for country, count in skipped.items():
                self.stdout.write(f"  shipping skipped: {country or '(whole method)'}: {count}")

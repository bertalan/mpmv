"""Templates the bare-text lint (I18N.5 2/3) does not flag, one reason per entry.

A key is a path prefix from the repository root. Staff-only admin pages keep their text in English
(I18N.5: staff-only admin text is not translated). Every entry must still match a template that
would otherwise be flagged.
"""

STAFF_ONLY = "staff-only admin page: its text stays English (I18N.5)"

ALLOWED: dict[str, str] = {
    "apps/ingest/templates/admin/ingest/daily_report.html": STAFF_ONLY,
    "apps/api/templates/admin/api/apiclient/rate_limit.html": STAFF_ONLY,
    "apps/tax/templates/admin/tax/taxregimechangerequest/review.html": STAFF_ONLY,
    "apps/orders/templates/email/orders/_non_fiscal.txt": (
        "picks the wording by email_language itself, one branch per language"
    ),
    "themes/ride/templates/layouts/base.html": (
        'false positive: ` class="no-js"` sits inside a block that fills an HTML tag'
    ),
}

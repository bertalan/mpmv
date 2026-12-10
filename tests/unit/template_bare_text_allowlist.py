"""Templates the bare-text lint (I18N.5 2/3) does not flag, one reason per entry.

A key is a path prefix from the repository root. Staff-only admin pages are formal-register text
that I18N.20 covers one scope at a time; the entries marked "I18N.5 2/3 follow-up" are still to be
wrapped in translate tags. Every entry must still match a template that would otherwise be flagged.
"""

FOLLOW_UP = "I18N.5 2/3 follow-up: staff-only admin page, text not wrapped yet"

ALLOWED: dict[str, str] = {
    "apps/ingest/templates/admin/ingest/daily_report.html": FOLLOW_UP,
    "apps/api/templates/admin/api/apiclient/rate_limit.html": FOLLOW_UP,
    "apps/tax/templates/admin/tax/taxregimechangerequest/review.html": FOLLOW_UP,
    "apps/orders/templates/email/orders/_non_fiscal.txt": (
        "picks the wording by email_language itself, one branch per language"
    ),
    "themes/ride/templates/layouts/base.html": (
        'false positive: ` class="no-js"` sits inside a block that fills an HTML tag'
    ),
}

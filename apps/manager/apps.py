from typing import Any

from django.apps import AppConfig
from django.core import checks
from django.db import DEFAULT_DB_ALIAS
from django.db.models.signals import post_migrate


def _grant_site_editor_pages(using: str = DEFAULT_DB_ALIAS, **kwargs: Any) -> None:
    """`post_migrate` (CORE.21): the site editor's page grant, once the page tree and the
    permission rows exist (a fresh or flushed database gets them after migration
    `0009_site_editor_role`)."""
    from django.contrib.auth.models import Group, Permission
    from django.contrib.contenttypes.models import ContentType
    from django.db import connections
    from wagtail.models import GroupPagePermission, Page

    from .site_editor_grant import grant_site_editor_page_access

    if using != DEFAULT_DB_ALIAS:
        return
    tables = connections[using].introspection.table_names()
    needed = (Group, Permission, ContentType, Page, GroupPagePermission)
    if not all(model._meta.db_table in tables for model in needed):
        return
    grant_site_editor_page_access(
        Group,
        Permission,
        Page,
        GroupPagePermission,
        ContentType,
    )


class ManagerConfig(AppConfig):
    """The Manager backoffice (CORE.17, spec 02 §Backoffice): an adapter like `api`, with views,
    templates and the navigation registry. No tables or business logic: one unmanaged model only
    carries the role permissions (CORE.18)."""

    unaudited_models = {"platformaccess": "unmanaged, no table: only carries permissions"}

    name = "apps.manager"
    label = "manager"

    def ready(self) -> None:
        from apps.compliance import ai_vendor_terms
        from apps.core import flags
        from apps.ingest import provider_terms

        from . import site_editor  # noqa: F401  # registers the page-permission narrower (CORE.21)
        from .checks import (
            check_gate_installed,
            check_manager_urls,
            check_role_drift,
            check_roles_matrix,
        )
        from .navigation import registry
        from .sections import register_built_in

        register_built_in(registry)
        provider_terms.register(  # ING.14: ingest never imports compliance, the adapter joins them
            provider_terms.Terms(
                version=ai_vendor_terms.VERSION,
                article_key=ai_vendor_terms.ARTICLE_KEY,
                liability_key=ai_vendor_terms.LIABILITY_KEY,
                languages=tuple(ai_vendor_terms.LANGUAGES),
                approved_languages=(ai_vendor_terms.APPROVED_LANGUAGE,),
                digest=ai_vendor_terms.text_digest,
            )
        )
        if not flags.is_registered("one_person_team"):
            flags.register(
                flags.FlagSpec(
                    "one_person_team",
                    "BO-13: one person may hold incompatible platform roles (small teams). "
                    "Switched on by a superuser; shown as a permanent warning.",
                )
            )
        checks.register(check_gate_installed, checks.Tags.security)
        checks.register(check_manager_urls, checks.Tags.urls)
        checks.register(check_roles_matrix)
        checks.register(check_role_drift, checks.Tags.database)
        post_migrate.connect(
            _grant_site_editor_pages, sender=self, dispatch_uid="manager.site_editor_grant"
        )

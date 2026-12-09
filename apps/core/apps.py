from typing import Any

from django.apps import AppConfig
from django.core import checks
from django.db import DEFAULT_DB_ALIAS
from django.db.models.signals import post_migrate


def _sync_language_state(using: str = DEFAULT_DB_ALIAS, **kwargs: Any) -> None:
    from .language_services import sync_language_state

    sync_language_state(using=using)


class CoreConfig(AppConfig):
    name = "apps.core"
    label = "core"

    # Audit policy (SEC.4, docs/dev/audit-trail.md), enforced by the core.E2xx system check.
    audited_models = ("platformoperator", "featureflag", "emailsuppression", "imagelicence")
    unaudited_models = {
        "auditlog": "the audit log itself (append-only)",
        "sitelanguages": "applied language set; written by the change_languages command, which "
        "audits it, and by the post-migrate hook that records added languages",
        "languageredirect": "retired language prefix; created by the change_languages command, "
        "which audits it",
        "heartbeat": "worker telemetry, not a domain change",
        "cachegeneration": "cache invalidation counter (ARC.40), not a domain change",
        "throttle": "login counters; the lockouts they cause are audited by accounts",
        "geocodecacheentry": "cache of public geocoding answers, not a domain change",
        "geocoderstate": "provider rate limiter and circuit breaker, operational state",
        "mediaimage": "Wagtail image: editor upload, logged in Wagtail's action log; its licence "
        "metadata is validated by the model (CMS.8)",
        "mediaimagerendition": "a resized copy of an image, made by templates",
        "svgcollection": "which collection accepts SVG logos; written by a data migration only, "
        "not editable in the admin",
        "outboxemail": "delivery queue of transactional email; its history is outboxemailevent",
        "outboxemailevent": "append-only delivery history of the outbox",
        # The job queue (ADR-0004) is used only through apps.core.tasks; its admin is read-only.
        "procrastinate.procrastinatejob": "background job queue, read-only admin",
        "procrastinate.procrastinateevent": "background job history, read-only admin",
    }

    def ready(self) -> None:
        from django.conf import settings
        from wagtail.documents import get_document_model

        from .checks import (
            check_admin_network_for_deploy,
            check_admin_network_settings,
            check_audit_policy,
            check_avif_support,
            check_business_time_zone,
            check_client_ip_settings,
            check_email_settings,
            check_encrypted_data,
            check_feature_flag_settings,
            check_field_encryption_keys,
            check_image_upload_limits,
            check_live_site_flags,
            check_operator_zones_in_database,
            check_privacy_pepper,
            check_public_forms,
            check_trusted_proxy_for_deploy,
            check_vendor_countries_are_eu,
            translation_models,
        )
        from .language_checks import (
            check_language_review,
            check_language_settings,
            check_language_state,
        )
        from .models import MediaImage, PlatformOperator
        from .public_cache import purge_on_change, register_boundary, versioned_boundary

        # SEO.6 2b: a replaced image or document changes the pages that show it.
        purge_on_change(MediaImage, "image")
        purge_on_change(get_document_model(), "document")
        # The operator's country decides the anonymous price; its validity starts and ends with
        # no write, so its dates cap the page lifetime.
        register_boundary(versioned_boundary(PlatformOperator))

        checks.register(translation_models)
        checks.register(check_audit_policy, checks.Tags.security)
        checks.register(check_public_forms, checks.Tags.security, checks.Tags.urls)
        checks.register(check_client_ip_settings, checks.Tags.security)
        checks.register(check_trusted_proxy_for_deploy, checks.Tags.security, deploy=True)
        checks.register(check_admin_network_settings, checks.Tags.security)
        checks.register(check_admin_network_for_deploy, checks.Tags.security, deploy=True)
        checks.register(check_field_encryption_keys, checks.Tags.security)
        checks.register(check_encrypted_data, checks.Tags.database)
        checks.register(check_vendor_countries_are_eu, checks.Tags.database)
        checks.register(check_feature_flag_settings)
        from .site_checks import check_site_hostname

        checks.register(check_site_hostname, checks.Tags.database)
        checks.register(check_language_settings)
        checks.register(check_language_review)
        checks.register(check_language_state, checks.Tags.database)
        post_migrate.connect(_sync_language_state, sender=self, dispatch_uid="core.language_state")
        checks.register(check_email_settings)
        checks.register(check_privacy_pepper, checks.Tags.security)
        checks.register(check_avif_support)
        checks.register(check_business_time_zone)  # ARC.27
        checks.register(check_operator_zones_in_database, checks.Tags.database)  # ORD.41
        checks.register(check_image_upload_limits)
        checks.register(check_live_site_flags, checks.Tags.security, deploy=True)

        # Pillow's decompression-bomb threshold is process-wide: set once here, to the upload
        # still-image decode cap (SEC.2), so every Pillow use of the process (uploads,
        # renditions, imports) sees the same value whatever ran before. Uploads above the cap
        # are refused by apps.core.uploads itself.
        from . import signals  # noqa: F401  (registers the receivers)
        from .uploads import configure_pillow

        configure_pillow(settings.WAGTAILIMAGES_MAX_IMAGE_PIXELS)

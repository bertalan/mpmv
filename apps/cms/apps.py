from typing import Any

from django.apps import AppConfig
from django.apps import apps as django_apps
from django.core import checks
from django.core.exceptions import ImproperlyConfigured
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.models.signals import post_delete, post_migrate, post_save, pre_save

from . import roles


def _sync_editor_roles(using: str = DEFAULT_DB_ALIAS, **kwargs: Any) -> None:
    from . import editor_roles

    editor_roles.sync_editor_roles(using=using)


def _ensure_snippet_workflow(using: str = DEFAULT_DB_ALIAS, **kwargs: Any) -> None:
    """`post_migrate`: the "Content snippet review" workflow exists (CMS.14)."""
    from wagtail.models import Workflow

    if using != DEFAULT_DB_ALIAS:
        return
    if Workflow._meta.db_table in connections[using].introspection.table_names():
        from .models import content_snippet_workflow

        content_snippet_workflow(create=True)


def _grant_new_page(
    sender: Any, instance: Any, created: bool, raw: bool = False, **kw: Any
) -> None:
    if created and not raw:
        from . import editor_roles

        editor_roles.grant_for_new_page(instance, using=kw.get("using") or DEFAULT_DB_ALIAS)


def _sync_locales(using: str = DEFAULT_DB_ALIAS, **kwargs: Any) -> None:
    from wagtail.models import Locale

    from . import services

    # A partial migrate (an older target) may not have created Wagtail's tables yet.
    if Locale._meta.db_table in connections[using].introspection.table_names():
        services.sync_locales(using=using)


class CmsConfig(AppConfig):
    name = "apps.cms"
    label = "cms"

    # Audit policy (SEC.4, docs/dev/audit-trail.md). Wagtail keeps a revision of every page edit
    # and logs page and snippet actions in its own history (Reports > Site history).
    audited_models = ("legalpageversion", "legalpagereview")
    unaudited_models = {
        "homepage": "Wagtail page: editor content with revisions and Wagtail's action log",
        "legalpage": "Wagtail page: each published text is an audited LegalPageVersion",
        "vendorrecruitmentpage": "Wagtail page: editor content with revisions and action log",
        "standardpage": "Wagtail page: editor content with revisions and Wagtail's action log",
        "formpage": "Wagtail page: editor content with revisions and Wagtail's action log",
        "formfield": "a field of a form page, saved and logged with its page",
        "blogindexpage": "Wagtail page: editor content with revisions and Wagtail's action log",
        "blogpostpage": "Wagtail page: editor content with revisions and Wagtail's action log",
        "blogauthor": "Wagtail snippet: a byline name, logged in Wagtail's action log",
        "termlandingpage": "Wagtail page: editor content with revisions and action log",
        "vendorlandingpage": "Wagtail page: editor content with revisions and action log",
        "editorroleseed": "marker row that a role was seeded once; no security data of its own",
        "contentsnippet": "Wagtail snippet: reusable text (CMS.14), revisions and action log",
        "navigationmenu": "Wagtail snippet: menu content, logged in Wagtail's action log",
        "footersettings": "Wagtail setting: footer content (CMS.17), public text and links",
        "footercolumn": "a column of the footer setting, saved with it",
        "socialprofile": "a public profile link of the footer setting, saved with it",
        "helpentry": "Wagtail snippet: help text (ARC.32), logged in Wagtail's action log",
        # Installed only for wagtail-localize's editor (I18N.3); its menu is hidden.
        "wagtaildocs.document": "Wagtail document: editor upload, logged in Wagtail's action log",
        # django-taggit (a Wagtail dependency) registers its tags in the staff admin.
        "taggit.tag": "free-text content tags, no security or money impact",
        "taggit.taggeditem": "a tag's assignment to an object (inline of the tag admin)",
    }

    def ready(self) -> None:
        from wagtail.signals import page_published

        from .checks import (
            check_base_url,
            check_reserved_root_slugs,
            check_snippet_workflow,
            check_vendor_guide_url,
            check_video_embed_origins,
        )
        from .models import LegalPage
        from .page_permissions import install as install_page_permissions
        from .signals import record_published_legal_page, sanitise_before_save

        install_page_permissions()

        checks.register(check_base_url, deploy=True)
        checks.register(check_vendor_guide_url)
        checks.register(check_video_embed_origins)
        checks.register(check_reserved_root_slugs, checks.Tags.database)
        checks.register(check_snippet_workflow, checks.Tags.database)
        from . import slugs

        slugs.install()  # no root-level page called like a route (ARC.37)
        _declare_page_restriction_forms()
        # After every migrate (and every test database flush): one Locale per configured
        # language, so adding a language to settings.LANGUAGES needs no migration (spec 09).
        post_migrate.connect(_sync_locales, sender=self, dispatch_uid="cms.sync_locales")
        # Every published text of a legal page is kept as a version (CMS.5).
        page_published.connect(
            record_published_legal_page, sender=LegalPage, dispatch_uid="cms.legal_versions"
        )
        # Editor roles (CORE.8, Q-58): groups and page grants after every migrate, and a grant
        # for every page created later in a part of the tree a role is bound to.
        post_migrate.connect(_sync_editor_roles, sender=self, dispatch_uid="cms.editor_roles")
        post_migrate.connect(
            _ensure_snippet_workflow, sender=self, dispatch_uid="cms.snippet_workflow"
        )
        from . import workflow

        workflow.install()  # nobody approves their own submission
        for label in roles.ROLE_PAGE_MODELS:
            post_save.connect(
                _grant_new_page,
                sender=django_apps.get_model(label),
                dispatch_uid=f"cms.role.{label}",
            )
        # Rich text written outside the editor is stored with the editor's allow-list (CMS.12).
        pre_save.connect(sanitise_before_save, dispatch_uid="cms.sanitise_rich_text")
        # The cached help answers (ARC.32) are dropped when an entry changes.
        from . import help as help_lookup
        from .models import HelpEntry

        post_save.connect(
            help_lookup.drop_cache, sender=HelpEntry, dispatch_uid="cms.help_cache_save"
        )
        post_delete.connect(
            help_lookup.drop_cache, sender=HelpEntry, dispatch_uid="cms.help_cache_delete"
        )
        # The cached footer (CMS.17) is dropped when its content or a linked page changes.
        from wagtail.signals import page_unpublished

        from . import footer_cache
        from .models import FooterColumn, FooterSettings, SocialProfile

        for model in (FooterSettings, FooterColumn, SocialProfile):
            label = model.__name__.lower()
            post_save.connect(
                footer_cache.drop_footer_cache,
                sender=model,
                dispatch_uid=f"cms.footer_cache_save.{label}",
            )
            post_delete.connect(
                footer_cache.drop_footer_cache,
                sender=model,
                dispatch_uid=f"cms.footer_cache_delete.{label}",
            )
        page_published.connect(
            footer_cache.drop_footer_cache, dispatch_uid="cms.footer_cache_published"
        )
        page_unpublished.connect(
            footer_cache.drop_footer_cache, dispatch_uid="cms.footer_cache_unpublished"
        )
        # ARC.40 (lane-b review): a deleted page (Wagtail's own pre-delete unpublish already
        # covers a live one) or a moved page (a new URL) changes the links too.
        from wagtail.models import Page
        from wagtail.signals import post_page_move

        post_delete.connect(
            footer_cache.drop_footer_cache, sender=Page, dispatch_uid="cms.footer_cache_page_delete"
        )
        post_page_move.connect(
            footer_cache.drop_footer_cache, dispatch_uid="cms.footer_cache_page_move"
        )
        # Pages and fragments that show a reusable snippet (CMS.14) are dropped when its live
        # text changes: a publish, an unpublish or a delete, never a draft.
        from wagtail.signals import published, unpublished

        from . import snippet_cache
        from .models import ContentSnippet

        published.connect(
            snippet_cache.drop_snippet_cache,
            sender=ContentSnippet,
            dispatch_uid="cms.snippet_cache_published",
        )
        unpublished.connect(
            snippet_cache.drop_snippet_cache,
            sender=ContentSnippet,
            dispatch_uid="cms.snippet_cache_unpublished",
        )
        post_delete.connect(
            snippet_cache.drop_snippet_cache,
            sender=ContentSnippet,
            dispatch_uid="cms.snippet_cache_delete",
        )
        _guard_editor()


def _declare_page_restriction_forms() -> None:
    """SEC.14: Wagtail's page privacy forms are anonymous POSTs we do not own; the sweep (SEC.13)
    reads their protection from these declarations."""
    from apps.core.public_forms import FormSpec, Kind, Protection, declare_public_form

    templates = ("wagtailcore/password_required.html",)
    declare_public_form(
        "wagtailcore_authenticate_with_password",
        FormSpec(
            Kind.PUBLIC,
            "Open a page shared by password",
            "SEC.14",
            Protection.CAPTCHA,
            rate_limit="per IP bucket, and per restriction on wrong passwords only with a higher "
            "threshold (locking a page needs captcha-solved wrong guesses), in "
            "PageRestrictionProtectionMiddleware",
            templates=templates,
        ),
        view="wagtail.views.authenticate_with_password",
    )
    declare_public_form(
        "wagtailcore_login",
        FormSpec(
            Kind.PUBLIC,
            "Sign in to see a page shared with logged-in users",
            "SEC.14",
            Protection.CAPTCHA,
            rate_limit="per IP bucket in PageRestrictionProtectionMiddleware; lockout in "
            "authenticate() (CORE.5)",
            templates=("wagtailcore/login.html",),
        ),
        view="django.contrib.auth.views.LoginView",
    )


def _guard_editor() -> None:
    """The editor opens any stored rich text (CMS.12, F2).

    Wagtail's Draftail converter asserts on stored HTML it would not write (an `<img>` in a
    field without the image feature). Text from an import or a seed can hold such an element, so
    the converter reads the sanitised text: the editor shows what a save would store.

    Written against Wagtail 8.1 (`wagtail>=8.1,<8.2`). It is verified here, at startup, so a
    Wagtail upgrade that renames the method or changes its behaviour fails the deploy, not the
    first editor who opens such a page.
    """
    from wagtail.admin.rich_text.converters.contentstate import ContentstateConverter
    from wagtail.rich_text import features as feature_registry

    from . import engine

    if not hasattr(ContentstateConverter, "from_database_format"):
        raise ImproperlyConfigured("CMS.12: ContentstateConverter.from_database_format is gone")
    if getattr(ContentstateConverter.from_database_format, "_cms12", False):
        return
    original = ContentstateConverter.from_database_format

    def from_database_format(self: Any, html: str) -> Any:
        features = self.features
        if features is None:
            features = feature_registry.get_default_features()
        return original(self, engine.sanitise_rich_text(html, features))

    from_database_format._cms12 = True  # type: ignore[attr-defined]
    ContentstateConverter.from_database_format = from_database_format
    try:
        ContentstateConverter(["bold"]).from_database_format("<p>a</p><p><img src=x></p><p>b</p>")
    except Exception as error:
        raise ImproperlyConfigured(f"CMS.12: the editor guard does not hold: {error!r}") from error

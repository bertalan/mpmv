"""CORE.21: the site editor grant waits for a missing page tree and raises on a broken one."""

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from wagtail.models import GroupPagePermission, Page

from apps.manager.site_editor_grant import GROUP, grant_site_editor_page_access

pytestmark = pytest.mark.django_db

MODELS = (Group, Permission, Page, GroupPagePermission, ContentType)


def _grants() -> int:
    return int(GroupPagePermission.objects.filter(group__name=GROUP).count())


def test_it_grants_once_and_a_second_run_changes_nothing() -> None:
    Group.objects.get_or_create(name=GROUP)
    GroupPagePermission.objects.filter(group__name=GROUP).delete()
    assert grant_site_editor_page_access(*MODELS) is True
    assert grant_site_editor_page_access(*MODELS) is True
    assert _grants() == 1


def test_an_empty_page_tree_defers_instead_of_raising() -> None:
    Group.objects.get_or_create(name=GROUP)
    GroupPagePermission.objects.all().delete()
    Page.objects.all().delete()
    assert grant_site_editor_page_access(*MODELS) is False
    assert _grants() == 0


def test_a_missing_group_defers() -> None:
    Group.objects.filter(name=GROUP).delete()
    assert grant_site_editor_page_access(*MODELS) is False


def test_a_missing_permission_row_is_created_and_the_grant_is_made() -> None:
    Group.objects.get_or_create(name=GROUP)
    GroupPagePermission.objects.filter(group__name=GROUP).delete()
    # Other grants hold the row; drop them with it so the row can go.
    GroupPagePermission.objects.all().delete()
    Permission.objects.filter(
        codename="change_page", content_type__app_label="wagtailcore"
    ).delete()
    assert grant_site_editor_page_access(*MODELS) is True
    assert _grants() == 1


def test_pages_without_a_root_is_a_broken_tree_and_raises() -> None:
    Group.objects.get_or_create(name=GROUP)
    Page.objects.filter(depth=1).update(depth=2)
    with pytest.raises(RuntimeError, match="no root"):
        grant_site_editor_page_access(*MODELS)

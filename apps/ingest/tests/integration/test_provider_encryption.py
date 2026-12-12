"""ING.14 on the SEC.3/SEC.16 key ring: the vendor's AI key is an `EncryptedCharField` of a row
with a `public_id`, so it is covered by row binding, rotation, `verify_column` and `core.E305`."""

import io
import secrets
from typing import Any

import pytest
from django.core import checks
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import override_settings

from apps.core.audit import AuditContext
from apps.core.checks import check_encrypted_data
from apps.core.crypto import DecryptionError, generate_key, key_id_of
from apps.core.encryption import encrypted_columns
from apps.core.fields import EncryptedCharField
from apps.core.services import rotate_field_keys
from apps.ingest.models import VendorAIProvider
from apps.ingest.tests.factories import VendorAIProviderFactory

pytestmark = pytest.mark.django_db
CTX = AuditContext(actor_id=None, actor_label="command:test", source="command")


def raw(row: VendorAIProvider) -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT api_key FROM ingest_vendoraiprovider WHERE id = %s", [row.pk])
        found = cursor.fetchone()
    assert found is not None
    return str(found[0])


def set_raw(row: VendorAIProvider, token: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE ingest_vendoraiprovider SET api_key = %s WHERE id = %s", [token, row.pk]
        )


def run(*args: Any) -> str:
    out = io.StringIO()
    call_command(*args, stdout=out)
    return out.getvalue()


def test_the_key_is_a_covered_encrypted_column() -> None:
    field = VendorAIProvider._meta.get_field("api_key")
    assert isinstance(field, EncryptedCharField)
    assert any(
        c.model is VendorAIProvider and c.field.name == "api_key" for c in encrypted_columns()
    )


def test_the_key_is_encrypted_at_rest_and_bound_to_its_row() -> None:
    key = secrets.token_urlsafe(24)
    row = VendorAIProviderFactory.create(api_key=key)
    token = raw(row)
    assert token.startswith("enc2:")
    assert key not in token
    assert VendorAIProvider.objects.get(pk=row.pk).api_key == key


def test_a_ciphertext_copied_to_another_vendors_row_does_not_decrypt() -> None:
    victim = VendorAIProviderFactory.create()
    thief = VendorAIProviderFactory.create()
    assert victim.vendor_id != thief.vendor_id
    set_raw(thief, raw(victim))
    with pytest.raises(DecryptionError):
        VendorAIProvider.objects.get(pk=thief.pk).api_key  # noqa: B018
    assert VendorAIProvider.objects.get(pk=victim.pk).api_key == victim.api_key


def test_two_vendors_swapped_ciphertexts_do_not_decrypt() -> None:
    a, b = VendorAIProviderFactory.create(), VendorAIProviderFactory.create()
    token_a, token_b = raw(a), raw(b)
    set_raw(a, token_b)
    set_raw(b, token_a)
    for row in (a, b):
        with pytest.raises(DecryptionError):
            VendorAIProvider.objects.get(pk=row.pk).api_key  # noqa: B018


def test_a_plaintext_cannot_be_written_around_the_row() -> None:
    row = VendorAIProviderFactory.create()
    with pytest.raises(Exception, match="bound to its row"):
        VendorAIProvider.objects.filter(pk=row.pk).update(api_key=secrets.token_urlsafe(16))


def test_the_key_rotates_with_the_field_key_ring() -> None:
    from django.conf import settings

    row = VendorAIProviderFactory.create()
    old, new = str(settings.FIELD_ENCRYPTION_KEYS[0]), generate_key("rot")
    with override_settings(FIELD_ENCRYPTION_KEYS=[new, old]):
        rotate_field_keys(ctx=CTX)
        assert key_id_of(raw(row)) == "rot"
    with override_settings(FIELD_ENCRYPTION_KEYS=[new]):  # the old key can be retired
        assert VendorAIProvider.objects.get(pk=row.pk).api_key == row.api_key


def test_verify_encrypted_data_reads_the_bound_keys() -> None:
    row = VendorAIProviderFactory.create()
    assert "ingest.vendoraiprovider.api_key" in run("verify_encrypted_data")
    set_raw(row, raw(VendorAIProviderFactory.create()))
    with pytest.raises(CommandError):
        run("verify_encrypted_data")


def test_a_vendor_key_the_ring_cannot_decrypt_is_a_system_error() -> None:
    VendorAIProviderFactory.create()
    messages: list[checks.CheckMessage] = check_encrypted_data(None, databases=["default"])
    assert messages == []
    with override_settings(FIELD_ENCRYPTION_KEYS=[generate_key("other")]):
        messages = check_encrypted_data(None, databases=["default"])
    assert "core.E303" in [m.id for m in messages]


def test_the_model_never_shows_the_key() -> None:
    key = secrets.token_urlsafe(24)
    row = VendorAIProviderFactory.create(api_key=key)
    assert key not in repr(row)
    assert key not in str(row)

"""SEC.3 and SEC.16: the reusable encrypted model fields and the key configuration check, without a
database. SEC.16: every value written is bound to its row (`public_id`).

Models are declared in an isolated app registry; keys are generated at runtime.
"""

import io
import uuid
from typing import Any

import pytest
from django.core import checks
from django.core.exceptions import FieldError, ImproperlyConfigured, ValidationError
from django.core.management import call_command
from django.db import models
from django.test import override_settings
from django.test.utils import isolate_apps

from apps.core.checks import check_field_encryption_keys
from apps.core.crypto import (
    BOUND_PREFIX,
    DecryptionError,
    generate_key,
    key_id_of,
    parse_keys,
)
from apps.core.encryption import Sealed, configured_keyring
from apps.core.fields import EncryptedCharField, EncryptedTextField


def ids(messages: list[checks.CheckMessage]) -> list[str]:
    return [message.id or "" for message in messages]


def secret_model() -> Any:
    class Secret(models.Model):  # noqa: DJ008
        public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
        account = EncryptedCharField(max_length=34, blank=True)
        notes = EncryptedTextField(blank=True, null=True)

        class Meta:
            app_label = "core"

    return Secret


def stored(instance: Any, name: str) -> Any:
    """What a save writes in the column: the field's pre_save, prepared for the database."""
    field = instance._meta.get_field(name)
    return field.get_prep_value(field.pre_save(instance, add=True))


def loaded(model: Any, public_id: uuid.UUID, **raw: Any) -> Any:
    """An instance read from the database, the columns holding `raw`."""
    names = ["id", "public_id", "account", "notes"]
    values = [1, public_id, "", None]
    for name, value in raw.items():
        values[names.index(name)] = model._meta.get_field(name).from_db_value(value, None, None)
    return model.from_db("default", names, values)


@isolate_apps("apps.core")
def test_values_are_encrypted_for_the_database_and_decrypted_back() -> None:
    model = secret_model()
    row = model(account="IT60X0542811101000000123456")
    token = stored(row, "account")
    assert "123456" not in token
    assert token.startswith(f"{BOUND_PREFIX}:")
    assert key_id_of(token) == configured_keyring().primary_id
    assert row.account == "IT60X0542811101000000123456"  # the instance keeps the plaintext
    assert loaded(model, row.public_id, account=token).account == row.account


@isolate_apps("apps.core")
def test_a_value_moved_to_another_row_does_not_decrypt() -> None:
    model = secret_model()
    first = model(account="IT60X0542811101000000123456")
    second = model(account="IT60X0542811101000000654321")
    first_token, second_token = stored(first, "account"), stored(second, "account")
    for public_id, token in ((first.public_id, second_token), (second.public_id, first_token)):
        swapped = loaded(model, public_id, account=token)
        with pytest.raises(DecryptionError, match=r"core\.secret\.account"):
            swapped.account  # noqa: B018 (the read is the test)


@isolate_apps("apps.core")
def test_a_column_bound_sec3_value_still_reads_and_is_rewritten_bound() -> None:
    model = secret_model()
    legacy = configured_keyring().encrypt(
        "IT60X0542811101000000123456", context="core.secret.account"
    )
    row = loaded(model, uuid.uuid4(), account=legacy)
    assert row.account == "IT60X0542811101000000123456"
    assert stored(row, "account").startswith(f"{BOUND_PREFIX}:")


@isolate_apps("apps.core")
def test_an_unread_value_is_sealed_and_its_repr_shows_no_token() -> None:
    model = secret_model()
    token = stored(model(account="IT60X0542811101000000123456"), "account")
    row = loaded(model, uuid.uuid4(), account=token)
    sealed = row.__dict__["account"]
    assert isinstance(sealed, Sealed)
    assert token not in repr(sealed)
    assert token.rsplit(":", 1)[1] not in str(sealed)


@isolate_apps("apps.core")
def test_a_value_without_its_row_cannot_be_written() -> None:
    field = secret_model()._meta.get_field("account")
    with pytest.raises(FieldError, match="bound to its row"):
        field.get_prep_value("IT60X0542811101000000123456")  # what QuerySet.update() does


@isolate_apps("apps.core")
def test_a_row_without_its_public_id_cannot_be_sealed() -> None:
    row = secret_model()(account="IT60X0542811101000000123456", public_id=None)
    with pytest.raises(ValueError, match="public_id"):
        stored(row, "account")


@isolate_apps("apps.core")
def test_a_model_without_public_id_fails_the_field_check() -> None:
    class Unbound(models.Model):  # noqa: DJ008
        account = EncryptedCharField(max_length=34, blank=True)

        class Meta:
            app_label = "core"

    assert ids(Unbound._meta.get_field("account").check()) == ["core.E305"]
    assert secret_model()._meta.get_field("account").check() == []


@isolate_apps("apps.core")
def test_the_column_is_text_whatever_the_plaintext_length() -> None:
    field = secret_model()._meta.get_field("account")
    assert field.get_internal_type() == "TextField"
    assert field.max_length == 34  # still validates the plaintext


@isolate_apps("apps.core")
def test_the_plaintext_length_is_validated() -> None:
    field = secret_model()._meta.get_field("account")
    with pytest.raises(ValidationError):
        field.clean("X" * 35, None)


@isolate_apps("apps.core")
def test_empty_and_null_values_stay_as_they_are() -> None:
    model = secret_model()
    account, notes = model._meta.get_field("account"), model._meta.get_field("notes")
    assert account.get_prep_value("") == ""
    assert account.from_db_value("", None, None) == ""
    assert notes.get_prep_value(None) is None
    assert notes.from_db_value(None, None, None) is None


@isolate_apps("apps.core")
def test_a_value_bound_to_another_column_does_not_decrypt() -> None:
    model = secret_model()
    row = model(account="secret")
    moved = loaded(model, row.public_id, notes=stored(row, "account"))
    with pytest.raises(DecryptionError, match=r"core\.secret\.notes"):
        moved.notes  # noqa: B018 (the read is the test)


@isolate_apps("apps.core")
def test_cleartext_in_the_database_fails_loudly() -> None:
    row = loaded(secret_model(), uuid.uuid4(), account="IT60X0542811101000000123456")
    with pytest.raises(DecryptionError, match=r"core\.secret\.account"):
        row.account  # noqa: B018 (the read is the test)


@isolate_apps("apps.core")
def test_searching_an_encrypted_field_is_refused() -> None:
    model = secret_model()
    with pytest.raises(FieldError, match="encrypted"):
        model.objects.filter(account="IT60X0542811101000000123456")
    with pytest.raises(FieldError):
        model.objects.filter(account__icontains="1234")
    with pytest.raises(FieldError):
        model.objects.filter(account__in=["a", "b"])
    with pytest.raises(FieldError):
        model.objects.filter(account__upper="A")


@isolate_apps("apps.core")
def test_empty_and_null_lookups_are_allowed() -> None:
    model = secret_model()
    assert "account" in str(model.objects.filter(account="").query)
    assert "IS NULL" in str(model.objects.filter(notes__isnull=True).query)


@isolate_apps("apps.core")
@pytest.mark.parametrize("ordering", ["account", "-notes", "pk"])
def test_ordering_by_an_encrypted_field_is_refused(ordering: str) -> None:
    model = secret_model()
    query = model.objects.order_by("pk", ordering).query
    if ordering == "pk":
        assert "ORDER BY" in str(query)
        return
    with pytest.raises(FieldError, match="encrypted"):
        str(query)  # the ciphertext order is random: sorting by it would mislead


@isolate_apps("apps.core")
def test_an_encrypted_field_in_the_default_ordering_is_refused() -> None:
    class Sorted(models.Model):  # noqa: DJ008
        account = EncryptedCharField(max_length=34, blank=True)

        class Meta:
            app_label = "core"
            ordering = ["account"]

    with pytest.raises(FieldError, match="encrypted"):
        str(Sorted._default_manager.all().query)


@isolate_apps("apps.core")
def test_empty_and_null_lookups_still_work_in_a_subquery() -> None:
    model = secret_model()
    inner = model.objects.filter(account="", notes__isnull=True).values("pk")
    sql = str(model.objects.filter(models.Exists(inner)).query)
    assert "EXISTS" in sql
    assert "IS NULL" in sql
    sql = str(model.objects.filter(pk__in=inner).query)
    assert "IN (SELECT" in sql


@isolate_apps("apps.core")
def test_selecting_an_encrypted_field_still_works() -> None:
    model = secret_model()
    assert "account" in str(model.objects.values("account").query)
    assert "account" in str(model.objects.only("account").query)


@isolate_apps("apps.core")
def test_the_field_deconstructs_for_migrations() -> None:
    field = secret_model()._meta.get_field("account")
    _, path, _, kwargs = field.deconstruct()
    assert path == "apps.core.fields.EncryptedCharField"
    assert kwargs["max_length"] == 34


@override_settings(FIELD_ENCRYPTION_KEYS=[])
def test_missing_keys_fail_the_system_check_and_any_use() -> None:
    assert ids(check_field_encryption_keys(None)) == ["core.E301"]
    with pytest.raises(ImproperlyConfigured, match="MPMV_FIELD_ENCRYPTION_KEYS"):
        configured_keyring()


def test_malformed_keys_fail_the_system_check_without_showing_them() -> None:
    bad = "k1:" + "A" * 10
    with override_settings(FIELD_ENCRYPTION_KEYS=[bad]):
        messages = check_field_encryption_keys(None)
    assert ids(messages) == ["core.E302"]
    assert "A" * 10 not in str(messages[0])


def test_valid_keys_pass_the_system_check() -> None:
    with override_settings(FIELD_ENCRYPTION_KEYS=[generate_key("k2"), generate_key("k1")]):
        assert check_field_encryption_keys(None) == []
        assert configured_keyring().primary_id == "k2"


def test_the_test_settings_generate_a_key_at_runtime() -> None:
    assert configured_keyring().primary_id == "test"


def test_the_key_command_prints_a_new_valid_key() -> None:
    out = io.StringIO()
    call_command("generate_field_key", "k3", stdout=out)
    assert parse_keys([out.getvalue().strip()]).primary_id == "k3"

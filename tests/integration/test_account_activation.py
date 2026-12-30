"""CORE.19 slice 1: batches of account activation and service messages (spec 02).

Real PostgreSQL, the ARC.16 outbox only (no mail leaves the process).
"""

import datetime as dt
import secrets
import threading

import pytest
from django.apps import apps as django_apps
from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction
from pytest_django.fixtures import Settings

from apps.accounts import activation, services
from apps.accounts.activation import ActivationRefused
from apps.accounts.models import ActionLinkUse, ActivationBatch, ActivationRecipient, User
from apps.accounts.tests.factories import (
    ActivationBatchFactory,
    ActivationRecipientFactory,
    UserFactory,
)
from apps.core.audit import AuditContext
from apps.core.models import AuditLog, OutboxEmail
from apps.manager.role_groups import sync_role_groups
from apps.vendors.tests.factories import VendorMemberFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="test", source=AuditLog.Source.SYSTEM)
T0 = dt.datetime(2026, 12, 1, 9, 0, tzinfo=dt.UTC)


@pytest.fixture(autouse=True)
def site(settings: Settings) -> None:
    settings.SITE_BASE_URL = "https://shop.example.test"


@pytest.fixture
def support() -> User:
    return UserFactory.create(platform_role="support")


@pytest.fixture
def owner() -> User:
    return UserFactory.create(platform_role="owner", permissions=["core.platform_owner"])


@pytest.fixture
def role_groups() -> None:
    """Seed the role groups again. A transactional test flushes the database when it ends, which
    drops the groups the data migrations seeded, so a transactional test that runs after
    another one would find none. Each transactional test asks for this, whatever the order."""
    sync_role_groups(Group, Permission, ContentType, django_apps.get_model)


def customers(count: int) -> list[User]:
    """Accounts with no usable password, as the migration loads them."""
    tag = secrets.token_hex(4)
    return User.objects.bulk_create(
        [
            User(email=f"c{n}-{tag}@example.test", password="!" + secrets.token_hex(8))
            for n in range(count)
        ]
    )


def member() -> User:
    user = VendorMemberFactory.create().user
    user.set_unusable_password()
    user.save()
    return user


def prepare(actor: User, users: list[User], **kwargs: object) -> ActivationBatch:
    kwargs.setdefault("step_up_verified", True)
    batch, _ = activation.prepare_batch(users, actor=actor, ctx=CTX, **kwargs)  # type: ignore[arg-type]
    return batch


def approve(batch: ActivationBatch, owner: User) -> None:
    if batch.status == ActivationBatch.Status.APPROVED:  # a small batch is approved on preparation
        return
    activation.approve_batch(batch, approver=owner, ctx=CTX, step_up_verified=True)


def mails() -> list[OutboxEmail]:
    return list(OutboxEmail.objects.order_by("created_at", "id"))


def test_default_rate_is_500_an_hour(settings: Settings) -> None:
    assert settings.ACTIVATION_RATE_PER_HOUR == 500


def test_batch_is_sent_at_the_configured_rate_and_no_faster(
    owner: User, settings: Settings
) -> None:
    settings.ACTIVATION_RATE_PER_HOUR = 40
    batch = prepare(owner, customers(100))
    approve(batch, owner)
    activation.send_due(ctx=CTX, now=T0)
    assert len(mails()) == 40
    activation.send_due(ctx=CTX, now=T0 + dt.timedelta(minutes=30))
    activation.send_due(ctx=CTX, now=T0 + dt.timedelta(minutes=59))
    assert len(mails()) == 40
    activation.send_due(ctx=CTX, now=T0 + dt.timedelta(minutes=61))
    assert len(mails()) == 80
    activation.send_due(ctx=CTX, now=T0 + dt.timedelta(minutes=122))
    assert len(mails()) == 100


def test_rate_counts_every_batch_together(owner: User, settings: Settings) -> None:
    settings.ACTIVATION_RATE_PER_HOUR = 30
    for users in (customers(25), customers(25)[:0]):
        if users:
            approve(prepare(owner, users), owner)
    approve(prepare(owner, [member() for _ in range(25)]), owner)
    activation.send_due(ctx=CTX, now=T0)
    assert len(mails()) == 30


def test_batch_is_not_sent_before_the_owner_approves(support: User, owner: User) -> None:
    batch = prepare(support, customers(21))
    assert batch.status == ActivationBatch.Status.PENDING_APPROVAL
    activation.send_due(ctx=CTX, now=T0)
    assert mails() == []
    approve(batch, owner)
    activation.send_due(ctx=CTX, now=T0)
    assert len(mails()) == 21


def test_support_cannot_send_to_21_but_can_to_20(support: User) -> None:
    assert prepare(support, customers(20)).status == ActivationBatch.Status.APPROVED
    users = User.objects.bulk_create(
        [User(email=f"d{n}@example.test", password="!x") for n in range(21)]
    )
    assert prepare(UserFactory.create(platform_role="support"), users).status == (
        ActivationBatch.Status.PENDING_APPROVAL
    )


def test_a_big_batch_cannot_be_cut_in_small_ones(support: User) -> None:
    first = prepare(support, customers(20))
    more = User.objects.bulk_create([User(email="more@example.test", password="!x")])
    second = prepare(support, more)
    assert first.status == ActivationBatch.Status.APPROVED
    assert second.status == ActivationBatch.Status.PENDING_APPROVAL


def test_small_batch_needs_a_step_up(support: User) -> None:
    with pytest.raises(ActivationRefused):
        prepare(support, customers(3), step_up_verified=False)
    assert ActivationBatch.objects.count() == 0


def test_only_the_platform_owner_approves_and_with_a_step_up(support: User, owner: User) -> None:
    batch = prepare(support, customers(21))
    with pytest.raises(PermissionDenied):
        activation.approve_batch(batch, approver=support, ctx=CTX, step_up_verified=True)
    with pytest.raises(ActivationRefused):
        activation.approve_batch(batch, approver=owner, ctx=CTX, step_up_verified=False)
    batch.refresh_from_db()
    assert batch.status == ActivationBatch.Status.PENDING_APPROVAL
    approve(batch, owner)
    batch.refresh_from_db()
    assert (batch.status, batch.approved_by) == (ActivationBatch.Status.APPROVED, owner)
    with pytest.raises(ActivationRefused):  # not waiting any more
        activation.approve_batch(batch, approver=owner, ctx=CTX, step_up_verified=True)


def test_a_role_without_the_section_cannot_prepare() -> None:
    finance = UserFactory.create(platform_role="finance")
    with pytest.raises(PermissionDenied):
        prepare(finance, customers(1))
    with pytest.raises(PermissionDenied):
        prepare(UserFactory.create(), customers(1))


def test_vendor_members_get_a_link_on_the_site_url_and_customers_none(owner: User) -> None:
    vendor_user, customer = member(), customers(1)[0]
    approve(prepare(owner, [vendor_user, customer]), owner)
    activation.send_due(ctx=CTX, now=T0)
    by_address = {m.recipient: m for m in mails()}
    link = by_address[vendor_user.email]
    assert link.template_key == activation.LINK_TEMPLATE
    assert "https://shop.example.test/" in link.text_body
    notice = by_address[customer.email]
    assert notice.template_key == activation.NOTICE_TEMPLATE
    assert "http" not in notice.text_body
    assert "http" not in notice.html_body
    assert "/action" not in notice.text_body


def test_customer_batch_uses_the_informative_template_only(owner: User) -> None:
    batch = prepare(owner, customers(3))
    assert set(batch.recipients.values_list("kind", flat=True)) == {"notice"}
    approve(batch, owner)
    activation.send_due(ctx=CTX, now=T0)
    assert {m.template_key for m in mails()} == {activation.NOTICE_TEMPLATE}


def test_only_service_templates_exist() -> None:
    assert activation.TEMPLATES == ("accounts.activation_link", "accounts.service_notice")


def test_reminder_after_7_days_goes_only_to_those_who_have_not_completed(owner: User) -> None:
    waiting, done = member(), member()
    approve(prepare(owner, [waiting, done]), owner)
    activation.send_due(ctx=CTX, now=T0)
    assert len(mails()) == 2
    done.set_password(secrets.token_urlsafe(16))
    done.save()
    activation.send_due(ctx=CTX, now=T0 + dt.timedelta(days=6, hours=23))
    assert len(mails()) == 2
    activation.send_due(ctx=CTX, now=T0 + dt.timedelta(days=7, hours=1))
    sent = mails()
    assert len(sent) == 3
    assert sent[-1].recipient == waiting.email
    first = next(m for m in sent if m.recipient == waiting.email)
    assert sent[-1].subject != first.subject  # the reminder has its own subject (any language)
    activation.send_due(ctx=CTX, now=T0 + dt.timedelta(days=15))
    assert len(mails()) == 3  # one reminder only
    assert ActivationRecipient.objects.get(user=done).status == "sent"  # completed, not skipped


def test_an_account_that_set_a_password_before_its_turn_gets_nothing(owner: User) -> None:
    waiting, early = member(), member()
    approve(prepare(owner, [waiting, early]), owner)
    early.set_password(secrets.token_urlsafe(16))
    early.save()
    activation.send_due(ctx=CTX, now=T0)
    assert [m.recipient for m in mails()] == [waiting.email]
    assert ActivationRecipient.objects.get(user=early).status == "skipped"


def test_selection_leaves_out_usable_passwords_staff_and_inactive(owner: User) -> None:
    ok = customers(1)[0]
    UserFactory.create()  # usable password
    staff = UserFactory.create(staff=True)
    staff.set_unusable_password()
    staff.save()
    gone = User.objects.create(email="gone@example.test", password="!x", is_active=False)
    assert activation.select_users() == [ok]
    batch = prepare(owner, [ok, staff, gone])
    assert list(batch.recipients.values_list("user", flat=True)) == [ok.pk]
    with pytest.raises(ActivationRefused):
        prepare(owner, [staff, gone])


def test_never_logged_in_filter() -> None:
    a, b = customers(2)
    User.objects.filter(pk=b.pk).update(last_login=T0)
    assert activation.select_users(never_logged_in=True) == [a]


def test_dry_run_changes_nothing(owner: User) -> None:
    _batch, changes = activation.prepare_batch(
        customers(2), actor=owner, ctx=CTX, step_up_verified=True, dry_run=True
    )
    assert changes.summary()["create"] == 1
    assert ActivationBatch.objects.count() == 0
    approved = prepare(owner, customers(2))
    audits = AuditLog.objects.count()
    preview = activation.send_due(ctx=CTX, now=T0, dry_run=True)
    assert preview.summary()["create"] == 2  # the two outbox rows
    assert mails() == []
    assert AuditLog.objects.count() == audits
    assert set(approved.recipients.values_list("status", flat=True)) == {"pending"}


def test_every_step_is_audited_without_addresses(owner: User, support: User) -> None:
    batch = prepare(support, customers(21))
    approve(batch, owner)
    activation.send_due(ctx=CTX, now=T0, limit=2)
    actions = list(AuditLog.objects.values_list("action", flat=True))
    assert actions.count(activation.BATCH_PREPARED) == 1
    assert actions.count(activation.BATCH_APPROVED) == 1
    assert actions.count(activation.MESSAGE_SENT) == 2
    dump = " ".join(str(e.before) + str(e.after) for e in AuditLog.objects.all())
    assert "@example.test" not in dump


def test_resending_the_same_run_queues_nothing_twice(owner: User) -> None:
    approve(prepare(owner, customers(3)), owner)
    activation.send_due(ctx=CTX, now=T0)
    activation.send_due(ctx=CTX, now=T0 + dt.timedelta(hours=2))
    assert len(mails()) == 3


# --- review fixes (lane-b, #1230)


def link_token(mail: OutboxEmail) -> str:
    url = next(w for w in mail.text_body.split() if w.startswith(settings.SITE_BASE_URL))
    return str(url.rstrip("/").rsplit("/", 1)[-1])


def test_privileged_accounts_are_never_selected_or_mailed() -> None:
    plain, perm_holder, group_holder, owner_like = customers(4)
    perm_holder.user_permissions.add(Permission.objects.get(codename="platform_owner"))
    group_holder.groups.add(Group.objects.create(name="some-role"))
    owner_like.user_permissions.add(Permission.objects.get(codename="view_all_vendors"))
    assert activation.select_users(only=[plain, perm_holder, group_holder, owner_like]) == [plain]
    with pytest.raises(ActivationRefused):
        prepare(UserFactory.create(platform_role="support"), [perm_holder, group_holder])


def test_a_mailed_link_validates_for_its_recipient_and_nobody_else() -> None:
    owner = UserFactory.create(platform_role="owner", permissions=["core.platform_owner"])
    target, other = member(), member()
    prepare(owner, [target])
    activation.send_due(ctx=CTX, now=T0)
    mail = next(m for m in mails() if m.recipient == target.email)
    check = services.check_action_token(link_token(mail))
    assert check.refusal is None
    assert check.user == target
    # The link never goes through Continue (CORE.19 2/4: session-free), whoever is signed in.
    stranger = services.redeem_action_token(link_token(mail), session_user=other, ctx=CTX)
    assert stranger.refusal == "no_sign_in"


def test_the_link_alone_never_gives_a_vendor_member_a_session() -> None:
    owner = UserFactory.create(platform_role="owner", permissions=["core.platform_owner"])
    target = member()
    prepare(owner, [target])
    activation.send_due(ctx=CTX, now=T0)
    token = link_token(mails()[0])
    result = services.redeem_action_token(token, session_user=None, ctx=CTX)
    assert result.refusal == "no_sign_in"  # session-free: the activation page sets the password
    assert not ActionLinkUse.objects.exists()


def test_an_account_in_two_batches_gets_one_message(owner: User) -> None:
    users = customers(3)
    prepare(owner, users[:2])
    batch, changes = activation.prepare_batch(
        users[1:], actor=owner, ctx=CTX, step_up_verified=True
    )
    assert list(batch.recipients.values_list("user_id", flat=True)) == [users[2].pk]
    created = next(iter(changes.changes)).after
    assert created is not None
    assert created["left_out_already_open"] == 1
    with pytest.raises(ActivationRefused):
        prepare(owner, [users[0]])
    activation.send_due(ctx=CTX, now=T0)
    assert len(mails()) == 3


def test_the_support_cap_is_shared_by_all_support_staff() -> None:
    first, second = (UserFactory.create(platform_role="support") for _ in range(2))
    assert prepare(first, customers(11)).status == ActivationBatch.Status.APPROVED
    assert prepare(second, customers(11)).status == ActivationBatch.Status.PENDING_APPROVAL


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("role_groups")
def test_two_concurrent_support_batches_cannot_both_pass_the_cap() -> None:
    actors = [UserFactory.create(platform_role="support") for _ in range(2)]
    groups = [customers(20), customers(20)]
    barrier = threading.Barrier(2)

    def run(actor: User, users: list[User]) -> None:
        try:
            barrier.wait(timeout=10)
            prepare(actor, users)
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=args) for args in zip(actors, groups, strict=True)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    statuses = sorted(ActivationBatch.objects.values_list("status", flat=True))
    assert statuses == ["approved", "pending_approval"]


def test_cancelling_stops_unsent_messages_and_revokes_sent_links(owner: User) -> None:
    sent_to, waiting = member(), member()
    batch = prepare(owner, [sent_to])
    activation.send_due(ctx=CTX, now=T0)
    token = link_token(mails()[0])
    assert services.check_action_token(token).refusal is None
    later = prepare(owner, [waiting])
    changes = activation.cancel_batch(batch, actor=owner, ctx=CTX, dry_run=True)
    batch.refresh_from_db()
    assert batch.status == "approved"
    assert changes.summary()["update"] == 1
    activation.cancel_batch(batch, actor=owner, ctx=CTX)
    activation.cancel_batch(later, actor=owner, ctx=CTX)
    assert services.check_action_token(token).refusal == "revoked"
    assert set(later.recipients.values_list("status", flat=True)) == {"cancelled"}
    activation.send_due(ctx=CTX, now=T0 + dt.timedelta(days=8))  # no reminder either
    assert len(mails()) == 1
    assert AuditLog.objects.filter(action=activation.BATCH_CANCELLED).count() == 2
    with pytest.raises(ActivationRefused):
        activation.cancel_batch(batch, actor=owner, ctx=CTX)


def test_only_the_owner_or_the_preparer_cancels(owner: User, support: User) -> None:
    batch = prepare(owner, customers(2))
    with pytest.raises(PermissionDenied):
        activation.cancel_batch(batch, actor=support, ctx=CTX)
    mine = prepare(support, customers(2))
    activation.cancel_batch(mine, actor=support, ctx=CTX)


def test_an_invalid_address_is_skipped_with_an_audit_entry(owner: User) -> None:
    good, bad = customers(2)
    User.objects.filter(pk=bad.pk).update(email="not an address")
    prepare(owner, [good, bad])
    changes = activation.send_due(ctx=CTX, now=T0)
    assert len(mails()) == 1
    skipped = AuditLog.objects.get(action=activation.MESSAGE_SKIPPED)
    assert skipped.after is not None
    assert skipped.after["reason"] == "bad_address"
    assert any(c.after and c.after.get("reason") == "bad_address" for c in changes.changes)
    assert ActivationRecipient.objects.filter(status="skipped").count() == 1


def test_a_configuration_error_raises_instead_of_skipping(owner: User) -> None:
    prepare(owner, [member()])
    services._ACTION_PURPOSES.pop(activation.PURPOSE)
    try:
        with pytest.raises(ValueError, match="unknown action link purpose"):
            activation.send_due(ctx=CTX, now=T0)
    finally:
        activation.register_activation_purpose()
    assert set(ActivationRecipient.objects.values_list("status", flat=True)) == {"pending"}


def test_a_reminder_waits_when_the_hour_is_full(owner: User) -> None:
    prepare(owner, [member()])
    activation.send_due(ctx=CTX, now=T0)
    due = T0 + dt.timedelta(days=7)
    filler = prepare(owner, customers(2))
    activation.send_due(ctx=CTX, now=due, limit=2)  # the two notices use the hour
    assert filler.recipients.filter(status="sent").count() == 2
    assert len(mails()) == 3
    activation.send_due(ctx=CTX, now=due + dt.timedelta(hours=1, minutes=1), limit=2)
    assert len(mails()) == 4  # the reminder, once the hour has passed


def test_the_owner_may_approve_their_own_batch_and_it_is_audited_as_such(owner: User) -> None:
    batch = prepare(owner, customers(21))
    activation.approve_batch(batch, approver=owner, ctx=CTX, step_up_verified=True)
    assert AuditLog.objects.filter(action=activation.BATCH_SELF_APPROVED).count() == 1
    assert not AuditLog.objects.filter(action=activation.BATCH_APPROVED).exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("role_groups")
def test_cancel_waits_for_a_send_in_progress_and_nothing_is_sent_after_it() -> None:
    owner = UserFactory.create(platform_role="owner", permissions=["core.platform_owner"])
    batch = prepare(owner, customers(3))
    done = threading.Event()

    def cancel() -> None:
        try:
            activation.cancel_batch(batch, actor=owner, ctx=CTX)
            done.set()
        finally:
            connection.close()

    with transaction.atomic():
        activation._lock()  # a sender holds the lock, as `send_due` does for its whole run
        thread = threading.Thread(target=cancel)
        thread.start()
        assert not done.wait(timeout=1)  # the cancel waits for the sender
    thread.join(timeout=30)
    assert done.is_set()
    activation.send_due(ctx=CTX, now=T0)
    assert mails() == []


def test_the_export_lists_service_messages_and_the_erasure_deletes_them() -> None:
    from apps.compliance import gdpr

    user = UserFactory.create()
    row = ActivationRecipientFactory.create(
        user=user, batch=ActivationBatchFactory.create(), status="sent", sent_at=T0
    )
    data = gdpr.export_customer_data(user, ctx=CTX)
    assert data["service_messages"] == [
        {
            "kind": "notice",
            "status": "sent",
            "sent_at": T0.isoformat(),
            "reminder_sent_at": None,
        }
    ]
    assert row.user.email not in str(data["service_messages"])
    gdpr.anonymise_customer(user, ctx=CTX)
    assert not ActivationRecipient.objects.filter(user=user).exists()
    assert ActivationBatch.objects.count() == 1  # the batch keeps its counts, no personal data


def test_cancelling_returns_unsent_quota_but_not_what_was_sent(support: User) -> None:
    first = prepare(support, customers(20))
    activation.cancel_batch(first, actor=support, ctx=CTX)
    second = prepare(support, customers(20))  # nothing was sent: the quota is back
    assert second.status == ActivationBatch.Status.APPROVED
    activation.send_due(ctx=CTX, now=T0, limit=5)  # five of the second batch go out
    activation.cancel_batch(second, actor=support, ctx=CTX)
    # 5 sent stay counted: 15 more fit, 16 do not (and wait for the owner).
    assert prepare(support, customers(15)).status == ActivationBatch.Status.APPROVED
    assert prepare(support, customers(1)).status == ActivationBatch.Status.PENDING_APPROVAL


def test_revoking_links_writes_one_audit_row_without_a_token(owner: User) -> None:
    target = member()
    prepare(owner, [target])
    activation.send_due(ctx=CTX, now=T0)
    token = link_token(mails()[0])
    services.revoke_action_links(activation.PURPOSE, str(target.public_id), target, ctx=CTX)
    row = AuditLog.objects.get(action=services.ACTION_LINK_REVOKED)
    assert row.target_key == f"{activation.PURPOSE}:{target.public_id}"
    assert token not in f"{row.before}{row.after}{row.target_key}"
    assert services.check_action_token(token).refusal == "revoked"
    dry = services.revoke_action_links(
        activation.PURPOSE, str(target.public_id), target, ctx=CTX, dry_run=True
    )
    assert dry.summary()["update"] == 1
    assert AuditLog.objects.filter(action=services.ACTION_LINK_REVOKED).count() == 1

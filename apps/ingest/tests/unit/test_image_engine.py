"""ING.6: the pure plan of an image import (hash comparison, cover protection)."""

from apps.ingest import image_engine as ie


def incoming(ref: str, data: bytes) -> ie.IncomingImage:
    return ie.IncomingImage(source_ref=ref, data=data, title=ref)


def known(
    ref: str, data: bytes, *, cover: bool = False, locked: bool = False, row: int = 1
) -> ie.KnownImage:
    return ie.KnownImage(
        row_id=row,
        source_ref=ref,
        source_hash=ie.sha256_hex(data),
        is_cover=cover,
        cover_locked=locked,
    )


def kinds(plan: list[ie.PlannedImage]) -> list[str]:
    return [item.action for item in plan]


def test_the_hash_is_a_sha256_of_the_bytes() -> None:
    assert ie.sha256_hex(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def test_a_new_reference_is_added_and_the_same_hash_is_unchanged() -> None:
    plan = ie.plan_import([incoming("a", b"1"), incoming("b", b"2")], [known("a", b"1")])
    assert kinds(plan) == [ie.UNCHANGED, ie.ADD]


def test_a_changed_photo_is_a_replace_of_the_known_row() -> None:
    plan = ie.plan_import([incoming("a", b"new")], [known("a", b"old", row=7)])
    assert kinds(plan) == [ie.REPLACE]
    assert plan[0].replaces == 7


def test_a_replaced_unlocked_cover_hands_the_cover_to_the_new_photo() -> None:
    plan = ie.plan_import([incoming("a", b"new")], [known("a", b"old", cover=True)])
    assert plan[0].takes_cover is True
    assert plan[0].drop_old is True


def test_a_locked_cover_is_never_replaced_or_dropped() -> None:
    plan = ie.plan_import([incoming("a", b"new")], [known("a", b"old", cover=True, locked=True)])
    assert plan[0].takes_cover is False
    assert plan[0].drop_old is False


def test_the_same_bytes_under_two_references_are_added_once() -> None:
    plan = ie.plan_import([incoming("a", b"1"), incoming("b", b"1")], [])
    assert kinds(plan) == [ie.ADD, ie.DUPLICATE]


def test_bytes_already_in_the_gallery_under_another_reference_are_a_duplicate() -> None:
    plan = ie.plan_import([incoming("b", b"1")], [known("a", b"1")])
    assert kinds(plan) == [ie.DUPLICATE]


def test_the_first_photo_of_a_gallery_without_cover_takes_the_cover() -> None:
    plan = ie.plan_import([incoming("a", b"1"), incoming("b", b"2")], [])
    assert [item.takes_cover for item in plan] == [True, False]


def test_a_gallery_that_has_a_cover_keeps_it_for_a_new_photo() -> None:
    plan = ie.plan_import([incoming("b", b"2")], [known("a", b"1", cover=True)])
    assert plan[0].takes_cover is False


def test_bytes_a_person_uploaded_by_hand_are_a_duplicate_not_an_add() -> None:
    held = {ie.sha256_hex(b"1")}
    plan = ie.plan_import([incoming("b", b"1"), incoming("c", b"2")], [], held)
    assert kinds(plan) == [ie.DUPLICATE, ie.ADD]

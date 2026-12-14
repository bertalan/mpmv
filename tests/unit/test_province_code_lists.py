"""ORD.42: the shipping app's Italian province codes equal the vendors app's list.

Shipping does not import vendors (spec 01 graph), so `apps.shipping.provinces` keeps its own copy;
this guard, outside both apps, keeps the two identical."""

from apps.shipping.provinces import IT_PROVINCE_CODES
from apps.vendors.engine import PROVINCE_CODES


def test_the_two_italian_province_lists_are_the_same() -> None:
    assert IT_PROVINCE_CODES == PROVINCE_CODES

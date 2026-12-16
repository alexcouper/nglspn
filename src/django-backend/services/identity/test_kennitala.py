import pytest
from hamcrest import assert_that, equal_to

from services.identity.kennitala import is_personal_kennitala


def assert_personal(value: str) -> None:
    assert_that(is_personal_kennitala(value), equal_to(True))


def assert_not_personal(value: str) -> None:
    assert_that(is_personal_kennitala(value), equal_to(False))


@pytest.mark.parametrize("value", ["0101902079", "1507853089", "3112007049"])
def test_a_person_with_a_valid_check_digit_passes(value) -> None:
    assert_personal(value)


def test_a_wrong_check_digit_fails() -> None:
    assert_not_personal("0101902089")


def test_a_company_fails_even_with_a_valid_check_digit() -> None:
    assert_not_personal("5501692829")


@pytest.mark.parametrize("value", ["", "010190207", "01019020799", "01019O2079"])
def test_anything_but_ten_digits_fails(value) -> None:
    assert_not_personal(value)


def test_non_ascii_digits_fail() -> None:
    assert_not_personal("٠١٠١٩٠٢٠٧٩")

import pytest

from airhail_core.hearing import tidy
from airhail_core.safety import is_secret_field


@pytest.mark.parametrize("heard, written", [
    ("new invoice for 9.0.00.00.00.00.", "new invoice for 9000000000."),
    ("call 98.00.00.00.01 now", "call 9800000001 now"),
    ("sales on 28.12.2026", "sales on 28.12.2026"),
    ("version 1.2.3.4.5", "version 1.2.3.4.5"),
    ("price 12.50 for 500 mg", "price 12.50 for 500mg"),
])
def test_dots_leave_long_numbers_only(heard, written):
    assert tidy(heard) == written


def test_a_postcode_is_not_a_secret_pin():
    assert not is_secret_field("Pin Code") and not is_secret_field("Customer mobile")
    assert not is_secret_field("Search by Mobile, Name, Card Number")
    assert is_secret_field("Card Number") and is_secret_field("cardNumber")
    assert is_secret_field("Login PIN") and is_secret_field("Card PIN") and is_secret_field("password")

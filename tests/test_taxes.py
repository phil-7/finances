import pytest

from app import taxes


def test_federal_tax_applies_the_deduction_then_each_bracket():
    assert taxes.federal_tax(16100, "Single") == 0
    # 61,900 taxable: 12,400 at 10%, 38,000 at 12%, 11,500 at 22%
    assert taxes.federal_tax(78000, "Single") == pytest.approx(1240 + 4560 + 2530)


def test_top_bracket_has_no_upper_limit():
    difference = taxes.federal_tax(2_000_000, "Single") - taxes.federal_tax(1_900_000, "Single")
    assert difference == pytest.approx(37000)


def test_ohio_tax_starts_above_the_threshold():
    assert taxes.ohio_tax(28400, 1) == 0
    # 78,000 less one 2,100 exemption
    assert taxes.ohio_tax(78000, 1) == pytest.approx(332 + (75900 - 26050) * 0.0275)


def test_social_security_is_capped_and_medicare_is_not():
    assert taxes.social_security_tax(500000) == pytest.approx(184500 * 0.062)
    assert taxes.medicare_tax(300000) == pytest.approx(300000 * 0.0145 + 100000 * 0.009)

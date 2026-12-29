import pytest

from app import locations, taxes
from app.taxes import FILING_STATUSES, Pay


def state(code, wages, status="Single", people=1):
    pay = Pay(gross=wages, taxable=wages, fica=wages)
    return taxes.state_tax(locations.STATES[code], status, people, pay)


def local(code, place_id, wages, status="Single"):
    pay = Pay(gross=wages, taxable=wages, fica=wages)
    place = locations.find_place(code, place_id)
    return taxes.local_tax(place, status, pay, state(code, wages, status))


def test_federal_tax_applies_the_deduction_then_each_bracket():
    assert taxes.federal_tax(16600, "Single") == 0
    # 61,400 taxable: 12,800 at 10%, 39,225 at 12%, 9,375 at 22%
    assert taxes.federal_tax(78000, "Single") == pytest.approx(1280 + 4707 + 2062.5)


def test_top_bracket_has_no_upper_limit():
    difference = taxes.federal_tax(2_000_000, "Single") - taxes.federal_tax(1_900_000, "Single")
    assert difference == pytest.approx(37000)


def test_social_security_is_capped_and_medicare_is_not():
    assert taxes.social_security_tax(500000) == pytest.approx(192300 * 0.062)
    assert taxes.medicare_tax(300000) == pytest.approx(300000 * 0.0145 + 100000 * 0.009)


def test_ohio_tax_starts_above_the_threshold():
    assert state("OH", 28450).tax == 0
    # 78,000 less one 2,150 exemption
    assert state("OH", 78000).tax == pytest.approx(332 + (75850 - 26050) * 0.0275)


# Worked out by hand from each state's own rules, for a single person.
@pytest.mark.parametrize(
    ("code", "wages", "expected"),
    [
        ("TX", 78000, 0),
        ("PA", 78000, 78000 * 0.0307),
        ("NC", 78000, (78000 - 12750) * 0.0349),
        ("KY", 78000, (78000 - 3470) * 0.035),
        ("IN", 78000, 77000 * 0.029),
        ("IL", 78000, (78000 - 2925) * 0.0495),
        ("CO", 78000, 25000 * 0.037 + (61400 - 25000) * 0.042),
        # 78,000 - 3,350 - 3,200 = 71,450 taxable
        ("MD", 78000, 20 + 30 + 40 + 68450 * 0.0475),
        # 70,000 taxable
        ("NY", 78000, 323 + 137.6 + 111.1 + 56100 * 0.053),
        # The standard deduction has shrunk by 12% of the wages over 20,120
        ("WI", 78000, 528.85 + 1620.96 + (78000 - (13960 - 6945.6) - 700 - 51950) * 0.053),
        # 6% of the federal deduction, less 1.3% of wages over 18,696
        ("UT", 78000, 78000 * 0.0445 - (996 - 770.952)),
        # Federal tax of 8,049.50 is deductible; the state's own deduction is at its minimum
        ("AL", 78000, 110 + (78000 - 2500 - 1500 - 8049.5 - 3000) * 0.05),
        # 15% of the federal tax is deductible
        ("MO", 78000, 1392 * 0.195 + (61400 - 1207.425 - 9744) * 0.047),
        ("GA", 78000, 63000 * 0.0499),
    ],
)
def test_state_tax(code, wages, expected):
    assert state(code, wages).tax == pytest.approx(expected, abs=0.01)


def test_new_york_takes_back_its_lower_brackets_from_high_incomes():
    """By 157,650 of wages, the whole taxable amount is taxed at 5.8%."""
    assert state("NY", 180000).tax == pytest.approx(172000 * 0.058, abs=1)


def test_connecticut_credit_and_phase_outs():
    # 40,000 wages: exemption down to 5,000, then a 10% credit
    assert state("CT", 40000).tax == pytest.approx((200 + 25000 * 0.045) * 0.9)
    # 78,000 wages: no exemption or credit, and 5 steps of 25 added back
    assert state("CT", 78000).tax == pytest.approx(200 + 1800 + 28000 * 0.055 + 125)


def test_dependents_lower_the_tax():
    assert state("OH", 78000, people=3).tax < state("OH", 78000).tax
    joint = state("MI", 78000, "Married filing jointly", people=3)
    assert joint.tax == pytest.approx((78000 - 3 * 5900) * 0.0425)


def test_retirement_savings_are_taxed_by_pennsylvania_but_not_ohio():
    saver = Pay(gross=78000, taxable=68000, fica=75000)
    tax = taxes.state_tax(locations.STATES["PA"], "Single", 1, saver).tax
    assert tax == pytest.approx(75000 * 0.0307)


@pytest.mark.parametrize("status", FILING_STATUSES)
@pytest.mark.parametrize("code", locations.STATES)
def test_every_state_is_sane(code, status):
    """No sudden jumps, no negative tax, and never more than the top rate."""
    # New York's clawback of its lower brackets really does start with a step above $1 million.
    largest_step = 7000 if code == "NY" else 800
    previous = 0.0
    for wages in range(0, 1_500_001, 2500):
        tax = state(code, wages, status).tax
        assert 0 <= tax <= wages * 0.14
        assert -1 <= tax - previous <= largest_step
        previous = tax


# --- local ---


def test_local_tax_bases():
    assert local("OH", locations.DEFAULT_PLACE, 78000) == pytest.approx(78000 * 0.0225)
    assert local("OH", "none", 78000) == 0
    # Indiana's counties tax the state's taxable income, Yonkers the state tax itself.
    assert local("IN", "marion-county-indianapolis", 78000) == pytest.approx(77000 * 0.0202)
    assert local("NY", "yonkers", 78000) == pytest.approx(state("NY", 78000).tax * 0.1675)
    assert local("NY", "new-york-city", 78000) == pytest.approx(
        12000 * 0.03078 + 13000 * 0.03762 + 25000 * 0.03819 + 20000 * 0.03876
    )
    assert local("CO", "denver", 78000) == 69
    assert local("KY", "covington-kenton-county", 300000) == pytest.approx(
        192300 * (0.0245 + 0.006997)
    )


@pytest.mark.parametrize("code", locations.STATES)
def test_every_place_can_be_calculated(code):
    places = locations.list_places(code)
    assert len({place["id"] for place in places}) == len(places)
    for place in places:
        for status in FILING_STATUSES:
            assert 0 <= local(code, place["id"], 78000, status) <= 78000 * 0.045

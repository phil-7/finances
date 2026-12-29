"""Federal tax tables, and the formulas for federal, state and local tax.

State and local figures are in tax_data/ and are looked up by app/locations.py. To move to a new
tax year, update the numbers here and in those files.
"""

import math
from dataclasses import dataclass

TAX_YEAR = 2027

# Federal ordinary income rates: (start of the bracket, percent). IRS Rev. Proc. 2026-35.
FEDERAL_BRACKETS = {
    "Single": (
        (0, 10), (12800, 12), (52025, 22), (109125, 24), (208325, 32), (264550, 35), (661375, 37),
    ),
    "Married filing jointly": (
        (0, 10), (25600, 12), (104050, 22), (218250, 24), (416650, 32), (529100, 35), (793650, 37),
    ),
    "Married filing separately": (
        (0, 10), (12800, 12), (52025, 22), (109125, 24), (208325, 32), (264550, 35), (396825, 37),
    ),
    "Head of household": (
        (0, 10), (18250, 12), (69650, 22), (109100, 24), (208300, 32), (264550, 35), (661350, 37),
    ),
}  # fmt: skip
FILING_STATUSES = tuple(FEDERAL_BRACKETS)
JOINT = "Married filing jointly"
STANDARD_DEDUCTIONS = {
    "Single": 16600,
    "Married filing jointly": 33200,
    "Married filing separately": 16600,
    "Head of household": 24925,
}

# Employee share of FICA.
SOCIAL_SECURITY_RATE = 0.062
SOCIAL_SECURITY_WAGE_BASE = 192300
MEDICARE_RATE = 0.0145
ADDITIONAL_MEDICARE_RATE = 0.009
ADDITIONAL_MEDICARE_THRESHOLD = 200000


@dataclass(frozen=True)
class Pay:
    """A year of pay, before and after what payroll takes out ahead of tax."""

    gross: float
    taxable: float  # after every pre-tax deduction and pre-tax saving
    fica: float  # after pre-tax deductions only


@dataclass(frozen=True)
class StateTax:
    tax: float
    taxable: float  # what is left after the state's deductions; some local taxes are based on it


def bracket_tax(amount: float, brackets) -> float:
    """Each bracket is (start, percent) and taxes only the part of the amount inside it."""
    tax = 0.0
    for index, (start, percent) in enumerate(brackets):
        if amount <= start:
            break
        end = brackets[index + 1][0] if index + 1 < len(brackets) else amount
        tax += (min(amount, end) - start) * percent / 100
    return tax


# --- federal ---


def federal_tax(wages: float, filing_status: str) -> float:
    """Annual income tax after the standard deduction, before credits."""
    taxable = max(wages - STANDARD_DEDUCTIONS[filing_status], 0.0)
    return bracket_tax(taxable, FEDERAL_BRACKETS[filing_status])


def social_security_tax(fica_wages: float) -> float:
    return min(fica_wages, SOCIAL_SECURITY_WAGE_BASE) * SOCIAL_SECURITY_RATE


def medicare_tax(fica_wages: float) -> float:
    extra = max(fica_wages - ADDITIONAL_MEDICARE_THRESHOLD, 0.0) * ADDITIONAL_MEDICARE_RATE
    return fica_wages * MEDICARE_RATE + extra


# --- state ---
#
# A state in tax_data/states.json is brackets plus lists of deductions and credits. Any number
# there can be a single value, one value per filing status, or tiers: [[0, 2400], [40000, 2150]]
# means 2400, but 2150 when wages are over 40,000.


def _by_status(value, status: str):
    return value[status] if isinstance(value, dict) else value


def _amount(value, status: str, wages: float) -> float:
    value = _by_status(value, status)
    if isinstance(value, list):
        return next(amount for start, amount in reversed(value) if wages > start or start == 0)
    return value


def _steps(rule: dict, status: str, wages: float) -> int:
    """How many whole or part steps the wages are past the start."""
    over = wages - _by_status(rule["start"], status)
    return math.ceil(over / _by_status(rule["step"], status)) if over > 0 else 0


def _reduced(amount: float, rule: dict, status: str, wages: float) -> float:
    """Shrink a deduction or credit as wages rise, in whichever way the state does it."""
    if "brackets" in rule:
        cut = bracket_tax(wages, _by_status(rule["brackets"], status))
    elif "width" in rule:
        over = max(wages - _by_status(rule["start"], status), 0.0)
        cut = amount * over / _by_status(rule["width"], status)
    elif "percent" in rule:
        cut = amount * _steps(rule, status, wages) * rule["percent"] / 100
    else:
        cut = _by_status(rule["amount"], status) * _steps(rule, status, wages)
    return max(amount - cut, _by_status(rule.get("floor", 0), status))


def _total(items: list, status: str, people: int, wages: float) -> float:
    filers = 2 if status == JOINT else 1
    dependents = max(people - filers, 0)
    counts = {
        "return": 1,
        "filer": filers,
        "dependent": dependents,
        "dependent_after_first": max(dependents - 1, 0),
        "person": filers + dependents,
    }
    total = 0.0
    for item in items:
        amount = _amount(item["amount"], status, wages)
        amount += item.get("each_dependent", 0) * dependents
        if "reduce" in item:
            amount = _reduced(amount, item["reduce"], status, wages)
        total += amount * counts[item["per"]]
    return total


def state_tax(rules: dict, filing_status: str, people: int, pay: Pay) -> StateTax:
    """Annual state income tax. `people` is everyone on the tax return."""
    if "brackets" not in rules:
        return StateTax(0.0, 0.0)
    status = filing_status
    wages = {
        "taxable": pay.taxable,
        "fica": pay.fica,  # the state taxes retirement savings
        "before_savings": pay.gross - (pay.fica - pay.taxable),  # and the reverse
    }[rules.get("wages", "taxable")]

    taxable = wages - _total(rules.get("deductions", []), status, people, wages)
    if rule := rules.get("federal_tax_deduction"):
        share = _amount(rule["share"], status, wages) / 100
        cap = _amount(rule.get("cap", math.inf), status, wages)
        taxable -= min(federal_tax(pay.taxable, status) * share, cap)
    if cap := rules.get("fica_deduction_cap"):
        withheld = social_security_tax(pay.fica) + medicare_tax(pay.fica)
        taxable -= min(withheld, cap * (2 if status == JOINT else 1))
    taxable = max(taxable, 0.0)
    if wages <= _by_status(rules.get("no_tax_up_to", 0), status):
        return StateTax(0.0, taxable)

    tax = bracket_tax(taxable, _by_status(rules["brackets"], status))
    if "flat_tax_above" in rules:
        start, extra = rules["flat_tax_above"]
        tax += extra if taxable > start else 0.0
    for rule in rules.get("add_ons", []):
        steps = _steps(rule, status, taxable if rule["on"] == "taxable" else wages)
        tax += min(steps * _by_status(rule["amount"], status), _by_status(rule["max"], status))
    if rule := rules.get("recapture"):
        tax += _recapture(rule, status, taxable, wages)
    if table := rules.get("percent_credit"):
        tax *= 1 - _amount(table, status, wages) / 100
    tax -= _total(rules.get("credits", []), status, people, wages)
    return StateTax(max(tax, 0.0), taxable)


def _recapture(rule: dict, status: str, taxable: float, wages: float) -> float:
    """New York takes back the benefit of its lower brackets from higher incomes."""
    if wages <= rule["above"]:
        return 0.0
    rows = _by_status(rule["rows"], status)
    start, base, benefit = next(r for r in reversed(rows) if taxable > r[0] or r[0] == 0)
    over = max(wages - max(start, rule["above"]), 0.0)
    return base + benefit * min(over / rule["over"], 1.0)


# --- local ---


def local_tax(place: dict, filing_status: str, pay: Pay, state: StateTax) -> float:
    """Annual city or county income tax, before any credit for tax paid to another city."""
    if "annual" in place:
        return place["annual"] if pay.gross > 0 else 0.0
    base = {"state_taxable": state.taxable, "state_tax": state.tax}.get(place.get("on"), pay.gross)
    if "parts" in place:  # several taxes at once, some only up to a wage limit
        return sum(
            min(base, limit[0] if limit else base) * percent / 100
            for percent, *limit in place["parts"]
        )
    if "brackets" in place:
        return bracket_tax(base, _by_status(place["brackets"], filing_status))
    if "whole_rate" in place:  # one rate on everything, chosen by income
        return base * _amount(place["whole_rate"], filing_status, base) / 100
    return base * place["rate"] / 100

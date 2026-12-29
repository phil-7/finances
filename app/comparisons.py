"""What the budget would look like in another city, with another salary.

Each comparison starts from the current budget and changes only what is known about the new place.
It is worked out on copies, so the real budget is never touched.
"""

import math
from datetime import date

from sqlalchemy.orm import Session

from app import locations
from app.budget import POST_TAX, PRE_TAX, Budget, automatic_tax, is_per_paycheck, load_budget
from app.errors import InvalidInputError, NotFoundError
from app.models import Bill, Charge, Comparison, ComparisonCost, Income, Settings
from app.validation import check_amount, clean_name

# What a cost replaces. They are matched by name, because opening a CSV gives every entry a new id.
BILL, SAVING, MOVING, NEW = "bill", "saving", "moving", "new"
MAX_SALARY = 100_000_000


# --- building the other budget ---


def _copy(row, **changes):
    """A copy that isn't in the database session, so changing it can't be saved by accident."""
    return type(row)(**{c.key: getattr(row, c.key) for c in row.__table__.columns} | changes)


def _main_job(budget: Budget) -> Income | None:
    """The income a new salary replaces: the one that pays the most before tax."""
    jobs = [income for income in budget.incomes if income.tax_type == PRE_TAX]
    return max(jobs, key=budget.annual_income, default=None)


def _incomes(budget: Budget, salary: float) -> list[Income]:
    job = _main_job(budget)
    if job is None:
        new = Income(name="New salary", tax_type=PRE_TAX, frequency="salary", amount=salary)
        return [*budget.incomes, new]
    # Keeping the id lets percentages of this income follow the new salary.
    amount = salary if job.frequency == "salary" else salary / 12
    return [_copy(i, amount=amount) if i is job else i for i in budget.incomes]


def _replace(entries: list, kind: str, costs: dict) -> list:
    result = []
    seen = set()
    for entry in entries:
        amount = None if entry.name in seen else costs.get((kind, entry.name))
        seen.add(entry.name)
        if amount is None:
            result.append(entry)
        elif amount > 0:
            fixed = {"mode": "fixed", "value": amount, "basis": None, "basis_income_id": None}
            result.append(_copy(entry, **fixed))
    return result


def _budget_there(budget: Budget, comparison: Comparison, salary: float) -> Budget:
    costs = {(cost.kind, cost.name): cost.amount for cost in comparison.costs}
    bills = _replace(budget.bills, BILL, costs)
    charges = [c for c in budget.charges if (MOVING, c.category) not in costs]
    known = {charge.category for charge in budget.charges}
    for (kind, name), amount in costs.items():
        if kind == NEW:
            fields = {"kind": "bill", "tax_type": POST_TAX, "mode": "fixed", "value": amount}
            bills.append(Bill(name=name, **fields))
        elif kind == MOVING and amount > 0 and name in known:
            charges.append(Charge(category=name, amount=amount, date=date.today()))
    settings = Settings(
        filing_status=budget.settings.filing_status,
        ohio_exemptions=budget.settings.ohio_exemptions,
        avg_window=budget.settings.avg_window,
        state=comparison.state,
        place=comparison.place,
        local_rate=comparison.local_rate,
    )
    return Budget(
        settings=settings,
        incomes=_incomes(budget, salary),
        bills=bills,
        savings=_replace(budget.savings, SAVING, costs),
        charges=charges,
    )


def _salary_to_match(budget: Budget, comparison: Comparison, target: float) -> float | None:
    """The salary there that leaves as much over as today, rounded up to the next $100."""

    def enough(salary: float) -> bool:
        there = _budget_there(budget, comparison, salary)
        return there.monthly_summary()["left_over"] >= target - 0.001

    low, high = 0.0, 50_000.0
    while not enough(high):
        low, high = high, high * 2
        if high > MAX_SALARY:
            return None
    while high - low > 0.01:
        middle = (low + high) / 2
        low, high = (low, middle) if enough(middle) else (middle, high)
    return math.ceil((high - 0.01) / 100) * 100


# --- results ---


def _result(budget: Budget) -> dict:
    monthly, owed = budget.monthly_summary(), budget.monthly_taxes()
    spent = {row["label"]: row["amount"] for row in monthly["allocation"]}
    job = _main_job(budget)
    return {
        "salary": budget.annual_income(job) if job else 0.0,
        "paycheck": budget.biweekly_summary()["net_pay"],
        "gross": monthly["gross"],
        "federal_tax": owed["federal"],
        "fica": owed["social_security"] + owed["medicare"],
        "state_tax": owed["state"],
        "local_tax": owed["local"],
        "deductions": spent.get("Deductions", 0.0),
        "bills": spent.get("Bills", 0.0) + spent.get("Moving bills", 0.0),
        "savings": spent.get("Savings", 0.0),
        "left_over": monthly["left_over"],
    }


def _title(state: str, place_id: str, place: dict, city: str | None) -> str:
    listed = place_id not in (locations.NO_PLACE, locations.CUSTOM_PLACE)
    name = place["name"].split(" (")[0] if listed else city
    return f"{name}, {state}" if name else locations.STATES[state]["name"]


def _current_costs(budget: Budget) -> list[dict]:
    """Everything in the budget that could cost something else in another city."""
    costs = {}

    def add(kind: str, name: str, amount: float, unit: str, details: str) -> None:
        cost = {"kind": kind, "name": name, "amount": amount, "unit": unit, "details": details}
        costs.setdefault((kind, name), cost)

    for kind, entries in ((BILL, budget.bills), (SAVING, budget.savings)):
        for entry in entries:
            if automatic_tax(entry.name, entry.tax_type, entry.mode):
                continue
            each = is_per_paycheck(entry)
            amount = budget.biweekly_amount(entry) if each else budget.monthly_amount(entry)
            unit = "per paycheck" if each else "monthly"
            add(kind, entry.name, amount, unit, budget.details(entry))
    for category in budget.categories():
        amount = category["average"]
        add(MOVING, category["category"], amount, "monthly", f"${amount:,.2f} monthly average")
    return list(costs.values())


def _view(budget: Budget, comparison: Comparison, today: dict) -> dict:
    there = _budget_there(budget, comparison, comparison.salary)
    known = {(cost["kind"], cost["name"]) for cost in _current_costs(budget)}
    return {
        "id": comparison.id,
        "state": comparison.state,
        "place": comparison.place,
        "city": comparison.city,
        "local_rate": comparison.local_rate,
        "costs": [{"kind": c.kind, "name": c.name, "amount": c.amount} for c in comparison.costs],
        "title": _title(comparison.state, comparison.place, there.place, comparison.city),
        "notes": locations.notes(comparison.state, there.place),
        "unused": [
            c.name for c in comparison.costs if c.kind != NEW and (c.kind, c.name) not in known
        ],
        "salary_to_match": _salary_to_match(budget, comparison, today["left_over"]),
        **_result(there),
    }


def list_comparisons(db: Session) -> dict:
    budget = load_budget(db)
    settings, job = budget.settings, _main_job(budget)
    today = _result(budget)
    return {
        "job": job.name if job else None,
        "current_costs": _current_costs(budget),
        "today": {"title": _title(settings.state, settings.place, budget.place, None), **today},
        "comparisons": [
            _view(budget, comparison, today)
            for comparison in db.query(Comparison).order_by(Comparison.id)
        ],
    }


# --- saving ---


def _clean(db: Session, fields: dict) -> dict:
    if fields["state"] not in locations.STATES:
        raise InvalidInputError("Choose a state.")
    if not fields["place"]:
        raise InvalidInputError("Choose a city.")
    locations.find_place(fields["state"], fields["place"])
    city, rate = None, 0.0
    if fields["place"] in (locations.NO_PLACE, locations.CUSTOM_PLACE):
        city = clean_name(fields["city"] or "", "City name")
    if fields["place"] == locations.CUSTOM_PLACE:
        rate = locations.check_local_rate(fields["local_rate"])
    if check_amount(fields["salary"]) > MAX_SALARY:
        raise InvalidInputError("That salary is too large.")
    return {**fields, "city": city, "local_rate": rate, "costs": _clean_costs(db, fields["costs"])}


def _clean_costs(db: Session, costs: list[dict]) -> list[ComparisonCost]:
    known = {(cost["kind"], cost["name"]) for cost in _current_costs(load_budget(db))}
    result = {}
    for cost in costs:
        kind, amount = cost["kind"], cost["amount"]
        name = clean_name(cost["name"]) if kind == NEW else cost["name"]
        if kind == NEW:
            check_amount(amount)
            if automatic_tax(name, POST_TAX, "fixed"):
                raise InvalidInputError(f'"{name}" is already calculated for the new city.')
        elif (kind, name) not in known:
            raise InvalidInputError(f'"{name}" isn\'t in your budget any more. Reload the page.')
        elif not math.isfinite(amount) or amount < 0:
            raise InvalidInputError(f'The amount for "{name}" can\'t be below zero.')
        if (kind, name) in result:
            raise InvalidInputError(f'"{name}" is listed twice.')
        result[kind, name] = ComparisonCost(kind=kind, name=name, amount=amount)
    return list(result.values())


def _get(db: Session, comparison_id: int) -> Comparison:
    comparison = db.get(Comparison, comparison_id)
    if comparison is None:
        raise NotFoundError(f"Comparison {comparison_id} not found")
    return comparison


def _saved(db: Session, comparison: Comparison) -> dict:
    db.commit()
    budget = load_budget(db)
    return _view(budget, comparison, _result(budget))


def create_comparison(db: Session, fields: dict) -> dict:
    comparison = Comparison(**_clean(db, fields))
    db.add(comparison)
    return _saved(db, comparison)


def update_comparison(db: Session, comparison_id: int, fields: dict) -> dict:
    comparison = _get(db, comparison_id)
    for key, value in _clean(db, fields).items():
        setattr(comparison, key, value)
    return _saved(db, comparison)


def delete_comparison(db: Session, comparison_id: int) -> None:
    db.delete(_get(db, comparison_id))
    db.commit()

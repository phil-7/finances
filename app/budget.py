"""The budget calculations. Reads everything, writes nothing.

A salary is paid in 26 checks. The monthly budget uses two checks a month (salary / 13),
so the two extra checks each year are deliberately left out of it.
"""

from sqlalchemy.orm import Session

from app import locations, taxes
from app.models import Bill, Charge, Income, Saving, Settings
from app.settings import get_settings

PRE_TAX, POST_TAX = "pre-tax", "post-tax"
TAXABLE, AFTER_FEDERAL_FICA, INCOME = "taxable", "after_federal_fica", "income"

BASIS_LABELS = {
    PRE_TAX: "all pre-tax income",
    POST_TAX: "all post-tax income",
    TAXABLE: "taxable wages",
    AFTER_FEDERAL_FICA: "pay after federal + FICA",
}

# Post-tax entries with these names show the calculated estimate, not a typed-in amount.
AUTOMATIC_TAX_NAMES = {
    "federal": ("federal tax", "federal income tax"),
    "social_security": ("social security", "social security tax", "oasdi"),
    "medicare": ("medicare", "medicare tax"),
    "state": (
        "state tax",
        "state income tax",
        *(
            f"{state['name'].casefold()} {ending}"
            for state in locations.STATES.values()
            for ending in ("tax", "state tax", "income tax")
        ),
    ),
    "local": (
        "local tax",
        "local income tax",
        "city tax",
        "centerville tax",
        "centerville city tax",
        "centerville income tax",
    ),
}
# The state and local taxes are named after the place, in Budget.
FEDERAL_TAX_LABELS = {
    "federal": "Federal income tax",
    "social_security": "Social Security",
    "medicare": "Medicare",
}


def automatic_tax(name: str, tax_type: str, mode: str) -> str | None:
    if tax_type != POST_TAX or mode != "fixed":
        return None
    name = name.strip().casefold()
    return next((tax for tax, names in AUTOMATIC_TAX_NAMES.items() if name in names), None)


def _tax_of(entry: Bill | Saving) -> str | None:
    return automatic_tax(entry.name, entry.tax_type, entry.mode)


def is_per_paycheck(entry: Bill | Saving) -> bool:
    if isinstance(entry, Bill):
        return entry.kind == "deduction"
    return entry.period == "per_paycheck"


def _comes_from_paycheck(saving: Saving) -> bool:
    """Savings withheld by payroll: anything pre-tax, plus Roth TSP."""
    return saving.tax_type == PRE_TAX or saving.name.strip().casefold() == "roth tsp"


class Budget:
    def __init__(
        self,
        settings: Settings,
        incomes: list[Income],
        bills: list[Bill],
        savings: list[Saving],
        charges: list[Charge],
    ):
        self.settings = settings
        self.incomes = incomes
        self.bills = bills
        self.savings = savings
        self.charges = charges
        self.place = locations.find_place(settings.state, settings.place, settings.local_rate)
        state_label, local_label = locations.tax_labels(settings.state, settings.place, self.place)
        self.tax_labels = {**FEDERAL_TAX_LABELS, "state": state_label, "local": local_label}

    # --- income ---

    @staticmethod
    def monthly_income(income: Income) -> float:
        return income.amount / 13 if income.frequency == "salary" else income.amount

    @staticmethod
    def annual_income(income: Income) -> float:
        return income.amount if income.frequency == "salary" else income.amount * 12

    def _total_income(self, tax_type: str, amount) -> float:
        return sum(amount(i) for i in self.incomes if i.tax_type == tax_type)

    # --- annual wages and taxes ---

    def _annual_pre_tax(self, entries) -> float:
        return sum(
            self.monthly_amount(e) * (13 if is_per_paycheck(e) else 12)
            for e in entries
            if e.tax_type == PRE_TAX
        )

    def annual_gross_wages(self) -> float:
        return self._total_income(PRE_TAX, self.annual_income)

    def annual_taxable_wages(self) -> float:
        withheld = self._annual_pre_tax(self.bills) + self._annual_pre_tax(self.savings)
        return max(self.annual_gross_wages() - withheld, 0.0)

    def annual_fica_wages(self) -> float:
        """Pre-tax benefits lower FICA wages, but retirement savings do not."""
        return max(self.annual_gross_wages() - self._annual_pre_tax(self.bills), 0.0)

    def annual_taxes(self) -> dict[str, float]:
        status = self.settings.filing_status
        pay = taxes.Pay(
            gross=self.annual_gross_wages(),
            taxable=self.annual_taxable_wages(),
            fica=self.annual_fica_wages(),
        )
        rules = locations.STATES[self.settings.state]
        state = taxes.state_tax(rules, status, self.settings.ohio_exemptions, pay)
        return {
            "federal": taxes.federal_tax(pay.taxable, status),
            "social_security": taxes.social_security_tax(pay.fica),
            "medicare": taxes.medicare_tax(pay.fica),
            "state": state.tax,
            "local": taxes.local_tax(self.place, status, pay, state),
        }

    def _to_monthly(self, annual: float) -> float:
        has_salary = any(i.frequency == "salary" for i in self.incomes)
        return annual / (13 if has_salary else 12)

    def monthly_taxes(self) -> dict[str, float]:
        return {tax: self._to_monthly(amount) for tax, amount in self.annual_taxes().items()}

    def biweekly_taxes(self) -> dict[str, float]:
        return {tax: amount / 26 for tax, amount in self.annual_taxes().items()}

    # --- what a percentage is of ---

    def monthly_taxable_wages(self) -> float:
        withheld = sum(
            self.monthly_amount(e) for e in [*self.bills, *self.savings] if e.tax_type == PRE_TAX
        )
        return max(self._total_income(PRE_TAX, self.monthly_income) - withheld, 0.0)

    def _annual_after_federal_fica(self) -> float:
        owed = self.annual_taxes()
        withheld = owed["federal"] + owed["social_security"] + owed["medicare"]
        return max(self.annual_taxable_wages() - withheld, 0.0)

    def _basis_income(self, entry: Bill | Saving) -> Income | None:
        return next((i for i in self.incomes if i.id == entry.basis_income_id), None)

    def _monthly_basis(self, entry: Bill | Saving) -> float:
        if entry.basis == TAXABLE:
            return self.monthly_taxable_wages()
        if entry.basis == AFTER_FEDERAL_FICA:
            return self._to_monthly(self._annual_after_federal_fica())
        if entry.basis == INCOME:
            income = self._basis_income(entry)
            return self.monthly_income(income) if income else 0.0
        return self._total_income(entry.basis, self.monthly_income)

    def _annual_basis(self, entry: Bill | Saving) -> float:
        if entry.basis == TAXABLE:
            return self.annual_taxable_wages()
        if entry.basis == AFTER_FEDERAL_FICA:
            return self._annual_after_federal_fica()
        if entry.basis == INCOME:
            income = self._basis_income(entry)
            return self.annual_income(income) if income else 0.0
        return self._total_income(entry.basis, self.annual_income)

    # --- bills, deductions and savings ---

    def monthly_amount(self, entry: Bill | Saving) -> float:
        """Percentages use the current income, so they follow a raise automatically."""
        if tax := _tax_of(entry):
            return self.monthly_taxes()[tax]
        if entry.mode == "percent":
            return self._monthly_basis(entry) * entry.value / 100
        return entry.value * 2 if is_per_paycheck(entry) else entry.value

    def biweekly_amount(self, entry: Bill | Saving) -> float:
        if entry.mode == "percent":
            return self._annual_basis(entry) / 26 * entry.value / 100
        return entry.value if is_per_paycheck(entry) else entry.value * 12 / 26

    def details(self, entry: Bill | Saving) -> str:
        if tax := _tax_of(entry):
            return f"Automatic {self.tax_labels[tax]} estimate"
        when = "per paycheck" if is_per_paycheck(entry) else "monthly"
        if entry.mode == "fixed":
            return f"${entry.value:,.2f} {when}"
        if entry.basis == INCOME:
            income = self._basis_income(entry)
            basis = income.name if income else "a removed income"
        else:
            basis = BASIS_LABELS[entry.basis]
        return f"{entry.value:g}% of {basis}, {when}"

    def used_by(self, income: Income) -> list[str]:
        """Names of the percentages that would drop to $0 without this income."""
        return [e.name for e in [*self.bills, *self.savings] if e.basis_income_id == income.id]

    # --- moving bills ---

    def categories(self) -> list[dict]:
        """Total each category by month, then average its most recent months with entries."""
        totals: dict[str, dict[str, float]] = {}
        for charge in self.charges:
            months = totals.setdefault(charge.category, {})
            month = charge.date.strftime("%Y-%m")
            months[month] = months.get(month, 0.0) + charge.amount

        result = []
        for category, months in sorted(totals.items()):
            history = [{"month": m, "amount": a} for m, a in sorted(months.items())]
            recent = history[-self.settings.avg_window :]
            result.append(
                {
                    "category": category,
                    "average": sum(m["amount"] for m in recent) / len(recent),
                    "months_used": len(recent),
                    "months_total": len(history),
                    "history": history,
                }
            )
        return result

    # --- summaries ---

    def _entries(self, entries, tax_type: str, kind: str | None = None) -> list:
        """Matching entries, without the tax estimates, which are counted separately."""
        return [
            e
            for e in entries
            if e.tax_type == tax_type
            and (kind is None or e.kind == kind)
            and not (isinstance(e, Bill) and _tax_of(e))
        ]

    def monthly_summary(self) -> dict:
        pre_bills = self._entries(self.bills, PRE_TAX, "bill")
        post_bills = self._entries(self.bills, POST_TAX, "bill")
        categories = self.categories()
        items = [(e.name, self.monthly_amount(e)) for e in pre_bills + post_bills]
        items += [(f"{c['category']} (average)", c["average"]) for c in categories]
        return self._summary(
            amount=self.monthly_amount,
            income=self.monthly_income,
            owed=self.monthly_taxes(),
            savings=self.savings,
            pre_bills=pre_bills,
            post_bills=post_bills,
            average_bills=sum(c["average"] for c in categories),
            items=items,
        )

    def biweekly_summary(self) -> dict:
        """One paycheck: only what payroll withholds or is set per paycheck, no monthly bills."""
        savings = [s for s in self.savings if _comes_from_paycheck(s) or is_per_paycheck(s)]
        entries = [
            e for t in (PRE_TAX, POST_TAX) for e in self._entries(self.bills, t, "deduction")
        ]
        return self._summary(
            amount=self.biweekly_amount,
            income=lambda i: self.annual_income(i) / 26,
            owed=self.biweekly_taxes(),
            savings=savings,
            pre_bills=[],
            post_bills=[],
            average_bills=0.0,
            paycheck=True,
            items=[(e.name, self.biweekly_amount(e)) for e in entries + savings],
        )

    def _summary(
        self,
        *,
        amount,
        income,
        owed,
        savings,
        pre_bills,
        post_bills,
        average_bills,
        items,
        paycheck=False,
    ) -> dict:
        def total(entries) -> float:
            return sum(amount(e) for e in entries)

        pre_income = self._total_income(PRE_TAX, income)
        post_income = self._total_income(POST_TAX, income)
        pre_deductions = self._entries(self.bills, PRE_TAX, "deduction")
        post_deductions = self._entries(self.bills, POST_TAX, "deduction")
        pre_savings = self._entries(savings, PRE_TAX)
        post_savings = self._entries(savings, POST_TAX)

        taxable = max(pre_income - total(pre_deductions + pre_bills + pre_savings), 0.0)
        total_tax = sum(owed.values())
        net_pay = taxable - total_tax + post_income
        left_over = net_pay - total(post_deductions + post_bills + post_savings) - average_bills

        lines = []

        def line(label: str, value: float, style: str = "item") -> None:
            lines.append({"label": label, "amount": value, "style": style})

        def spend(entries) -> None:
            for entry in entries:
                line(entry.name, -amount(entry))

        line("Gross pay", pre_income, "main")
        spend(pre_deductions + pre_bills + pre_savings)
        line("Taxable pay", taxable, "total")
        for tax, owed_amount in owed.items():
            line(self.tax_labels[tax], 0 - owed_amount)  # 0 - 0 avoids showing "-$0.00"
        if paycheck:
            # Split at the amount that reaches the bank, so it can be checked against a pay stub.
            withheld = post_deductions + [s for s in post_savings if _comes_from_paycheck(s)]
            line("Pay after taxes", taxable - total_tax, "total")
            spend(withheld)
            net_pay = taxable - total_tax - total(withheld)
            line("Paycheck deposit (take-home)", net_pay, "total")
            if post_income:
                line("Post-tax income", post_income)
            spend([s for s in post_savings if not _comes_from_paycheck(s)])
        else:
            if post_income:
                line("Post-tax income", post_income)
            line("Net pay (take-home)", net_pay, "total")
            spend(post_deductions + post_bills)
            if average_bills:
                line("Moving bills (average)", -average_bills)
            spend(post_savings)
        line("Left over", left_over, "total")

        allocation = {
            "Taxes": total_tax,
            "Deductions": total(pre_deductions + post_deductions),
            "Bills": total(pre_bills + post_bills),
            "Moving bills": average_bills,
            "Savings": total(pre_savings + post_savings),
            "Left over": max(left_over, 0.0),
        }
        combined: dict[str, float] = {}
        for name, value in items:
            combined[name] = combined.get(name, 0.0) + value
        return {
            "gross": pre_income + post_income,
            "taxable": taxable,
            "total_tax": total_tax,
            "net_pay": net_pay,
            "left_over": left_over,
            "lines": lines,
            "allocation": _shares(allocation),
            "items": _shares(combined),
        }


def _shares(amounts: dict[str, float]) -> list[dict]:
    """Largest first, each with its share of the total. Skips anything under half a cent."""
    kept = {label: value for label, value in amounts.items() if value > 0.005}
    whole = sum(kept.values())
    return [
        {"label": label, "amount": value, "share": value / whole}
        for label, value in sorted(kept.items(), key=lambda pair: -pair[1])
    ]


def load_budget(db: Session) -> Budget:
    return Budget(
        settings=get_settings(db),
        incomes=db.query(Income).order_by(Income.id).all(),
        bills=db.query(Bill).order_by(Bill.id).all(),
        savings=db.query(Saving).order_by(Saving.id).all(),
        charges=db.query(Charge).order_by(Charge.date.desc(), Charge.id.desc()).all(),
    )


def summary(db: Session) -> dict:
    budget = load_budget(db)
    return {
        "tax_year": taxes.TAX_YEAR,
        "filing_status": budget.settings.filing_status,
        "tax_notes": locations.notes(budget.settings.state, budget.place),
        "monthly": budget.monthly_summary(),
        "biweekly": budget.biweekly_summary(),
        "categories": budget.categories(),
    }

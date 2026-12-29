# /// script
# requires-python = ">=3.9"
# dependencies = ["matplotlib"]
# ///
"""
Finance Tracker
---------------
Track incomes, bills/deductions, savings and "moving" (average) bills.

Run with uv:   uv run finance_tracker.py     (matplotlib is installed automatically)

Saving
  * Everything auto-saves to a CSV file in the same folder as this script.
  * On startup the most recently modified Finance Tracker CSV in that folder is
    loaded (other CSVs in the folder are ignored). If there isn't one, you start
    blank and finance_data.csv is created when you add your first entry.
  * "Save As..." writes a new CSV (handy for monthly snapshots); "Open..." loads
    another one.

Budget amounts are monthly figures. Annual salaries are budgeted as two
biweekly paychecks per month (annual salary / 13); the two extra checks are
intentionally excluded from the monthly budget.

The summary estimates 2026 federal, Social Security, Medicare, Ohio, and
Centerville city taxes. Roth TSP percentages can use pay after federal and FICA
withholding, before Ohio and Centerville taxes.
It is a budgeting estimate, not a tax-return calculation.
"""

import copy
import csv
import os
import uuid
from datetime import date
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

FOLDER = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FILENAME = "finance_data.csv"

LEGACY_CSV_FIELDS = ["section", "name", "type", "mode", "value", "basis", "date", "id"]
CSV_FIELDS = LEGACY_CSV_FIELDS + ["frequency", "period", "kind"]
SECTION_KEYS = ("incomes", "bills", "savings", "average_bills")
CSV_SECTION_TO_KEY = {
    "income": "incomes", "bill": "bills", "savings": "savings", "average_bill": "average_bills",
}
TAX_TYPES = ["pre-tax", "post-tax"]
MODE_FIXED = "Fixed amount"
MODE_PERCENT = "Percentage of income"

INCOME_MONTHLY = "monthly"
INCOME_SALARY = "salary"
INCOME_FREQUENCIES = {
    "Monthly amount": INCOME_MONTHLY,
    "Annual salary (26 paychecks)": INCOME_SALARY,
}
INCOME_FREQUENCY_LABELS = {value: key for key, value in INCOME_FREQUENCIES.items()}
PERIOD_MONTHLY = "monthly"
PERIOD_PAYCHECK = "per_paycheck"
PERIODS = {
    "Monthly": PERIOD_MONTHLY,
    "Per paycheck": PERIOD_PAYCHECK,
}
PERIOD_LABELS = {value: key for key, value in PERIODS.items()}
MAX_AVERAGE_MONTHS = 12
BILL = "bill"
DEDUCTION = "deduction"
ENTRY_KINDS = {
    "Monthly bill": BILL,
    "Paycheck deduction": DEDUCTION,
}
ENTRY_KIND_LABELS = {value: key for key, value in ENTRY_KINDS.items()}

# Tax year 2026 federal ordinary income rates and standard deductions.
FILING_STATUSES = (
    "Single", "Married filing jointly", "Married filing separately", "Head of household",
)
FEDERAL_BRACKETS = {
    "Single": (
        (12400, 0.10), (50400, 0.12), (105700, 0.22), (201775, 0.24),
        (256225, 0.32), (640600, 0.35), (None, 0.37),
    ),
    "Married filing jointly": (
        (24800, 0.10), (100800, 0.12), (211400, 0.22), (403550, 0.24),
        (512450, 0.32), (768700, 0.35), (None, 0.37),
    ),
    "Married filing separately": (
        (12400, 0.10), (50400, 0.12), (105700, 0.22), (201775, 0.24),
        (256225, 0.32), (384350, 0.35), (None, 0.37),
    ),
    "Head of household": (
        (17700, 0.10), (67450, 0.12), (105700, 0.22), (201750, 0.24),
        (256200, 0.32), (640600, 0.35), (None, 0.37),
    ),
}
STANDARD_DEDUCTIONS = {
    "Single": 16100,
    "Married filing jointly": 32200,
    "Married filing separately": 16100,
    "Head of household": 24150,
}

# 2026 Ohio individual income tax (Ohio Revised Code 5747.02 and 5747.025).
OHIO_TAXABLE_THRESHOLD = 26050
OHIO_TAX_AT_THRESHOLD = 332.00
OHIO_MARGINAL_RATE = 0.0275
OHIO_EXEMPTION_AMOUNTS = ((40000, 2350), (80000, 2100), (None, 1850))

# Centerville's published municipal income tax rate. The estimate does not
# account for a credit for income tax paid to another city.
CENTERVILLE_TAX_RATE = 0.0225

# 2026 employee FICA estimates. Additional Medicare withholding starts at $200,000.
SOCIAL_SECURITY_RATE = 0.062
SOCIAL_SECURITY_WAGE_BASE = 184500
MEDICARE_RATE = 0.0145
ADDITIONAL_MEDICARE_RATE = 0.009
ADDITIONAL_MEDICARE_WITHHOLDING_THRESHOLD = 200000

# Tax treatment of a bill / deduction / saving. Stored in the CSV as "pre-tax" / "post-tax".
#   pre-tax  = NON-TAXABLE: comes out of gross pay BEFORE tax, so it lowers taxable wages
#   post-tax = comes out of take-home pay AFTER tax is calculated
TYPE_LABELS = {"pre-tax": "Non-taxable (pre-tax)", "post-tax": "Post-tax"}
LABEL_TO_TYPE = {v: k for k, v in TYPE_LABELS.items()}
TYPE_SHORT = {"pre-tax": "Non-taxable", "post-tax": "Post-tax"}

# What a percentage can be based on
BASIS_GROSS = "All pre-tax income (gross pay)"
BASIS_POST = "All post-tax income"
BASIS_TAXABLE = "Taxable wages (after deductions)"
BASIS_AFTER_FEDERAL_FICA = "after_federal_fica"
BASIS_AFTER_FEDERAL_FICA_LABEL = "After federal + FICA (before state/local)"


def money(x):
    return f"-${abs(x):,.2f}" if x < 0 else f"${x:,.2f}"


def new_id():
    return uuid.uuid4().hex[:8]


def progressive_federal_tax(taxable_income, filing_status):
    """Estimate 2026 federal income tax before credits and other adjustments."""
    tax = 0.0
    lower = 0.0
    for upper, rate in FEDERAL_BRACKETS[filing_status]:
        amount = taxable_income - lower if upper is None else min(taxable_income, upper) - lower
        if amount > 0:
            tax += amount * rate
        if upper is None or taxable_income <= upper:
            break
        lower = upper
    return tax


def ohio_income_tax(taxable_income):
    """Estimate 2026 Ohio tax on non-business income before state tax credits."""
    if taxable_income <= OHIO_TAXABLE_THRESHOLD:
        return 0.0
    return OHIO_TAX_AT_THRESHOLD + (
        taxable_income - OHIO_TAXABLE_THRESHOLD) * OHIO_MARGINAL_RATE


def blank_data():
    return {
        "settings": {"filing_status": "Single", "ohio_exemptions": 1, "avg_window": 6},
        "incomes": [], "bills": [], "savings": [], "average_bills": [],
    }


# --------------------------------------------------------------------------
# CSV reading
# --------------------------------------------------------------------------
def _parse_row(data, row):
    def g(key):
        return (row.get(key) or "").strip()

    if not any(g(k) for k in CSV_FIELDS):
        return  # completely blank line

    section = g("section").lower()
    if section == "setting":
        key = g("name")
        if key == "filing_status":
            status = g("value")
            if status not in FILING_STATUSES:
                raise ValueError("bad filing status")
            data["settings"]["filing_status"] = status
        elif key == "ohio_exemptions":
            exemptions = int(float(g("value")))
            if not 1 <= exemptions <= 10:
                raise ValueError("bad Ohio exemption count")
            data["settings"]["ohio_exemptions"] = exemptions
        elif key == "avg_window":
            window = int(float(g("value")))
            data["settings"]["avg_window"] = min(
                MAX_AVERAGE_MONTHS, max(1, window))
        return

    if section not in CSV_SECTION_TO_KEY:
        raise ValueError("unknown section")
    name = g("name")
    if not name:
        raise ValueError("missing name")
    value = float(g("value").replace("$", "").replace(",", ""))
    if value <= 0:
        raise ValueError("value must be positive")

    when = g("date")
    try:
        date.fromisoformat(when)
    except ValueError:
        when = date.today().isoformat()
    rid = g("id") or new_id()

    if section == "average_bill":
        rec = {"id": rid, "category": name, "amount": value, "date": when}
    else:
        kind = g("type").lower()
        if kind not in TAX_TYPES:
            raise ValueError("type must be pre-tax or post-tax")
        if section == "income":
            frequency = g("frequency") or INCOME_MONTHLY
            if frequency not in (INCOME_MONTHLY, INCOME_SALARY):
                raise ValueError("unknown income frequency")
            if frequency == INCOME_SALARY:
                value /= 13.0
            rec = {"id": rid, "source": name, "type": kind, "amount": value,
                   "frequency": frequency, "date": when}
        else:
            mode = g("mode").lower() or "fixed"
            rec = {"id": rid, "description": name, "type": kind, "mode": mode, "date": when}
            period = g("period").lower() or PERIOD_MONTHLY
            if period not in (PERIOD_MONTHLY, PERIOD_PAYCHECK):
                raise ValueError("unknown payment period")
            if section == "bill":
                entry_kind = g("kind").lower()
                tax_name = name.casefold()
                automatic_tax = tax_name in {
                    "federal tax", "federal income tax", "state tax", "ohio tax",
                    "ohio state tax", "local tax", "city tax", "centerville tax",
                    "centerville city tax", "centerville income tax",
                    "social security", "social security tax", "oasdi",
                    "medicare", "medicare tax",
                } and kind == "post-tax" and mode == "fixed"
                if not entry_kind:
                    entry_kind = (
                        DEDUCTION if period == PERIOD_PAYCHECK or kind == "pre-tax"
                        or automatic_tax else BILL
                    )
                if entry_kind not in (BILL, DEDUCTION):
                    raise ValueError("unknown bill or deduction type")
                if (entry_kind == DEDUCTION and period == PERIOD_MONTHLY
                        and mode == "fixed" and not automatic_tax):
                    value /= 2
                if entry_kind == BILL and period == PERIOD_PAYCHECK and mode == "fixed":
                    value *= 2
                rec["kind"] = entry_kind
                rec["period"] = PERIOD_PAYCHECK if entry_kind == DEDUCTION else PERIOD_MONTHLY
            else:
                rec["period"] = period
            if mode == "percent":
                if value > 100:
                    raise ValueError("percent over 100")
                rec["percent"] = value
                rec["basis"] = g("basis") or "pre-tax"
                if rec["basis"] == "taxable" and kind == "pre-tax":
                    raise ValueError("non-taxable item can't be based on taxable wages")
                if rec["basis"] == BASIS_AFTER_FEDERAL_FICA and kind == "pre-tax":
                    raise ValueError("non-taxable item can't be based on after-tax wages")
            elif mode == "fixed":
                rec["amount"] = value
            else:
                raise ValueError("unknown mode")
    data[CSV_SECTION_TO_KEY[section]].append(rec)


def parse_csv(path):
    """Read a Finance Tracker CSV. Raises ValueError if it isn't one.
    Returns (data, number_of_unreadable_rows_skipped)."""
    data = blank_data()
    skipped = 0
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not set(LEGACY_CSV_FIELDS) <= set(reader.fieldnames):
            raise ValueError("Not a Finance Tracker file")
        for row in reader:
            try:
                _parse_row(data, row)
            except (ValueError, KeyError, TypeError):
                skipped += 1
    seen = set()
    for key in SECTION_KEYS:  # make sure every id is unique
        for rec in data[key]:
            while rec["id"] in seen:
                rec["id"] = new_id()
            seen.add(rec["id"])
    return data, skipped


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0


# --------------------------------------------------------------------------
# Data layer: loading, saving, calculations
# --------------------------------------------------------------------------
class Store:
    def __init__(self, folder):
        self.folder = folder
        self.path = None          # CSV currently in use (None = nothing saved yet)
        self.skipped = 0          # rows that couldn't be read on load
        self.on_error = None      # callback(exc) used when saving fails
        self.data = blank_data()
        self._load_most_recent()

    # ---- files --------------------------------------------------------------
    def _load_most_recent(self):
        try:
            names = [n for n in os.listdir(self.folder) if n.lower().endswith(".csv")]
        except OSError:
            return
        paths = sorted((os.path.join(self.folder, n) for n in names), key=_mtime, reverse=True)
        for p in paths:
            try:
                self.open(p)
                return
            except (OSError, ValueError, csv.Error):
                continue  # not one of ours - try the next most recent

    def open(self, path):
        data, skipped = parse_csv(path)
        self.data, self.skipped, self.path = data, skipped, path

    def _new_path(self):
        stem, ext = os.path.splitext(DEFAULT_FILENAME)
        path, n = os.path.join(self.folder, DEFAULT_FILENAME), 1
        while os.path.exists(path):  # never overwrite an unrelated file
            n += 1
            path = os.path.join(self.folder, f"{stem}_{n}{ext}")
        return path

    def _rows(self):
        d, s = self.data, self.data["settings"]
        yield ["setting", "filing_status", "", "", s["filing_status"], "", "", "", "", "", ""]
        yield ["setting", "ohio_exemptions", "", "", s["ohio_exemptions"], "", "", "", "", "", ""]
        yield ["setting", "avg_window", "", "", s["avg_window"], "", "", "", "", "", ""]
        for r in d["incomes"]:
            amount = r["amount"] * 13 if r.get("frequency") == INCOME_SALARY else r["amount"]
            yield ["income", r["source"], r["type"], "fixed", amount, "", r["date"], r["id"],
                   r.get("frequency", INCOME_MONTHLY), "", ""]
        for section, label in (("bills", "bill"), ("savings", "savings")):
            for r in d[section]:
                if r.get("mode", "fixed") == "percent":
                    yield [label, r["description"], r["type"], "percent", r["percent"],
                           r["basis"], r["date"], r["id"], "", r.get("period", PERIOD_MONTHLY),
                           r.get("kind", "")]
                else:
                    yield [label, r["description"], r["type"], "fixed", r["amount"],
                           "", r["date"], r["id"], "", r.get("period", PERIOD_MONTHLY),
                           r.get("kind", "")]
        for r in d["average_bills"]:
            yield ["average_bill", r["category"], "", "fixed", r["amount"], "", r["date"],
                   r["id"], "", PERIOD_MONTHLY, ""]

    def save(self):
        if self.path is None:
            self.path = self._new_path()
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(CSV_FIELDS)
                writer.writerows(self._rows())
            os.replace(tmp, self.path)  # atomic: never leaves a half-written file
        except OSError as exc:
            if self.on_error:
                self.on_error(exc)
            else:
                raise

    def save_as(self, path):
        self.path = path
        self.save()

    # ---- editing ------------------------------------------------------------
    def add(self, section, record):
        record["id"] = new_id()
        record.setdefault("date", date.today().isoformat())
        self.data[section].append(record)
        self.save()

    def update(self, section, rid, record):
        for i, old in enumerate(self.data[section]):
            if old["id"] == rid:
                new = dict(record)
                new["id"] = rid
                new.setdefault("date", old.get("date", date.today().isoformat()))
                self.data[section][i] = new
                break
        self.save()

    def delete(self, section, ids):
        ids = set(ids)
        self.data[section] = [r for r in self.data[section] if r["id"] not in ids]
        self.save()

    def delete_category(self, category):
        self.data["average_bills"] = [
            r for r in self.data["average_bills"] if r["category"] != category]
        self.save()

    def set_settings(self, filing_status=None, ohio_exemptions=None, avg_window=None):
        if filing_status is not None:
            self.data["settings"]["filing_status"] = filing_status
        if ohio_exemptions is not None:
            self.data["settings"]["ohio_exemptions"] = ohio_exemptions
        if avg_window is not None:
            self.data["settings"]["avg_window"] = avg_window
        self.save()

    # ---- percentage-based amounts ----------------------------------------------
    def income_base(self, basis):
        """Current total of the income a percentage is based on."""
        incomes = self.data["incomes"]
        if basis == "taxable":
            return self.taxable_wages()
        if basis == BASIS_AFTER_FEDERAL_FICA:
            return self.monthly_tax_amount(self.annual_income_base(basis))
        if basis in TAX_TYPES:
            return sum(i["amount"] for i in incomes if i["type"] == basis)
        if basis.startswith("income:"):
            rid = basis.split(":", 1)[1]
            for i in incomes:
                if i["id"] == rid:
                    return i["amount"]
        return 0.0

    def basis_text(self, basis):
        if basis == "pre-tax":
            return "all pre-tax income"
        if basis == "post-tax":
            return "all post-tax income"
        if basis == "taxable":
            return "taxable wages"
        if basis == BASIS_AFTER_FEDERAL_FICA:
            return BASIS_AFTER_FEDERAL_FICA_LABEL
        if basis.startswith("income:"):
            rid = basis.split(":", 1)[1]
            for i in self.data["incomes"]:
                if i["id"] == rid:
                    return i["source"]
            return "(removed income)"
        return basis

    def amount_of(self, rec):
        """Dollar amount of a record. Percentage items are recalculated from the
        CURRENT income every time, so they follow raises/changes automatically."""
        tax_kind = self.automatic_tax_kind(rec)
        if tax_kind == "federal":
            return self.monthly_federal_tax()
        if tax_kind == "social_security":
            return self.monthly_social_security_tax()
        if tax_kind == "medicare":
            return self.monthly_medicare_tax()
        if tax_kind == "ohio":
            return self.monthly_ohio_tax()
        if tax_kind == "centerville":
            return self.monthly_centerville_tax()
        if rec.get("mode", "fixed") == "percent":
            basis = rec.get("basis", "pre-tax")
            if (basis in ("taxable", BASIS_AFTER_FEDERAL_FICA)
                    and rec.get("type") == "pre-tax"):
                return 0.0  # would be circular (taxable wages depend on this item)
            monthly_basis = self.income_base(basis)
            return monthly_basis * rec.get("percent", 0) / 100.0
        amount = rec.get("amount", 0.0)
        if rec.get("period", PERIOD_MONTHLY) == PERIOD_PAYCHECK:
            amount *= 2
        return amount

    def annual_income_base(self, basis):
        if basis == "taxable":
            return self.annual_taxable_wages()
        if basis == BASIS_AFTER_FEDERAL_FICA:
            return max(
                self.annual_taxable_wages()
                - self.annual_federal_tax()
                - self.annual_social_security_tax()
                - self.annual_medicare_tax(),
                0.0,
            )
        if basis in TAX_TYPES:
            return sum(
                income["amount"] * (13 if income.get("frequency") == INCOME_SALARY else 12)
                for income in self.data["incomes"] if income["type"] == basis
            )
        if basis.startswith("income:"):
            rid = basis.split(":", 1)[1]
            for income in self.data["incomes"]:
                if income["id"] == rid:
                    return income["amount"] * (
                        13 if income.get("frequency") == INCOME_SALARY else 12)
        return 0.0

    def biweekly_income_base(self, basis):
        return self.annual_income_base(basis) / 26.0

    @staticmethod
    def is_paycheck_savings(rec):
        return (
            rec.get("type") == "pre-tax"
            or rec.get("description", "").strip().casefold() == "roth tsp"
        )

    def biweekly_amount_of(self, rec, section):
        tax_kind = self.automatic_tax_kind(rec) if section == "bills" else None
        if tax_kind == "federal":
            return self.annual_federal_tax() / 26.0
        if tax_kind == "social_security":
            return self.annual_social_security_tax() / 26.0
        if tax_kind == "medicare":
            return self.annual_medicare_tax() / 26.0
        if tax_kind == "ohio":
            return self.annual_ohio_tax() / 26.0
        if tax_kind == "centerville":
            return self.annual_centerville_tax() / 26.0
        if rec.get("mode", "fixed") == "percent":
            return self.biweekly_income_base(rec.get("basis", "pre-tax")) * (
                rec.get("percent", 0) / 100.0)
        if section == "bills":
            return self.amount_of(rec) / 2.0
        if rec.get("period", PERIOD_MONTHLY) == PERIOD_PAYCHECK:
            return rec.get("amount", 0.0)
        return self.amount_of(rec) * 12.0 / 26.0

    def taxable_wages(self):
        """Gross pay minus everything non-taxable (pre-tax bills, deductions and savings).
        This monthly budget figure is not the annual tax calculation base."""
        d = self.data
        gross = sum(i["amount"] for i in d["incomes"] if i["type"] == "pre-tax")
        non_taxable = sum(self.amount_of(r) for sec in ("bills", "savings")
                          for r in d[sec] if r.get("type") == "pre-tax")
        return max(gross - non_taxable, 0.0)

    @staticmethod
    def automatic_tax_kind(rec):
        if rec.get("type") != "post-tax" or rec.get("mode", "fixed") != "fixed":
            return None
        name = rec.get("description", "").strip().casefold()
        tax_names = {
            "federal": ("federal tax", "federal income tax"),
            "social_security": ("social security", "social security tax", "oasdi"),
            "medicare": ("medicare", "medicare tax"),
            "ohio": ("state tax", "ohio tax", "ohio state tax"),
            "centerville": (
                "local tax", "city tax", "centerville tax",
                "centerville city tax", "centerville income tax",
            ),
        }
        return next((kind for kind, names in tax_names.items() if name in names), None)

    def annual_gross_wages(self):
        return sum(
            income["amount"] * (13 if income.get("frequency") == INCOME_SALARY else 12)
            for income in self.data["incomes"] if income["type"] == "pre-tax"
        )

    def annual_taxable_wages(self):
        """Annualize recorded income and pre-tax deductions for tax estimation."""
        annual_deductions = 0.0
        for section in ("bills", "savings"):
            for rec in self.data[section]:
                if rec.get("type") != "pre-tax":
                    continue
                months = 13 if rec.get("period", PERIOD_MONTHLY) == PERIOD_PAYCHECK else 12
                annual_deductions += self.amount_of(rec) * months
        return max(self.annual_gross_wages() - annual_deductions, 0.0)

    def annual_fica_wages(self):
        """Estimate FICA wages, excluding pre-tax payroll benefits but not retirement savings."""
        annual_benefits = 0.0
        for rec in self.data["bills"]:
            if rec.get("type") != "pre-tax":
                continue
            periods = 13 if rec.get("period", PERIOD_MONTHLY) == PERIOD_PAYCHECK else 12
            annual_benefits += self.amount_of(rec) * periods
        return max(self.annual_gross_wages() - annual_benefits, 0.0)

    def annual_social_security_tax(self):
        taxable_wages = min(self.annual_fica_wages(), SOCIAL_SECURITY_WAGE_BASE)
        return taxable_wages * SOCIAL_SECURITY_RATE

    def annual_medicare_tax(self):
        wages = self.annual_fica_wages()
        regular_tax = wages * MEDICARE_RATE
        additional_tax = max(
            wages - ADDITIONAL_MEDICARE_WITHHOLDING_THRESHOLD, 0.0
        ) * ADDITIONAL_MEDICARE_RATE
        return regular_tax + additional_tax

    def annual_federal_tax(self):
        status = self.data["settings"]["filing_status"]
        taxable_income = max(
            self.annual_taxable_wages() - STANDARD_DEDUCTIONS[status], 0.0)
        return progressive_federal_tax(taxable_income, status)

    def annual_ohio_taxable_wages(self):
            ohio_agi_estimate = self.annual_taxable_wages()
            exemption_amount = OHIO_EXEMPTION_AMOUNTS[-1][1]
            for threshold, amount in OHIO_EXEMPTION_AMOUNTS:
                if threshold is None or ohio_agi_estimate <= threshold:
                    exemption_amount = amount
                    break
            exemptions = self.data["settings"]["ohio_exemptions"]
            return max(ohio_agi_estimate - exemptions * exemption_amount, 0.0)

    def annual_ohio_tax(self):
            return ohio_income_tax(self.annual_ohio_taxable_wages())

    def annual_centerville_tax(self):
            return self.annual_gross_wages() * CENTERVILLE_TAX_RATE

    def monthly_tax_amount(self, annual_amount):
            # A salary budget represents 24 of 26 checks; monthly-only income uses 12 months.
            has_biweekly_salary = any(
                income.get("frequency") == INCOME_SALARY for income in self.data["incomes"])
            return annual_amount / (13 if has_biweekly_salary else 12)

    def monthly_federal_tax(self):
            return self.monthly_tax_amount(self.annual_federal_tax())

    def monthly_ohio_tax(self):
            return self.monthly_tax_amount(self.annual_ohio_tax())

    def monthly_centerville_tax(self):
            return self.monthly_tax_amount(self.annual_centerville_tax())

    def monthly_social_security_tax(self):
            return self.monthly_tax_amount(self.annual_social_security_tax())

    def monthly_medicare_tax(self):
            return self.monthly_tax_amount(self.annual_medicare_tax())

    def dependents_of_income(self, income_ids):
        wanted = {f"income:{i}" for i in income_ids}
        return [r["description"] for sec in ("bills", "savings") for r in self.data[sec]
                if r.get("mode") == "percent" and r.get("basis") in wanted]

    # ---- moving / average bills -------------------------------------------
    def category_stats(self):
        """Average each category's totals for its most recent N recorded months."""
        n = max(1, int(self.data["settings"]["avg_window"]))
        groups = {}
        for reading in self.data["average_bills"]:
            month = reading["date"][:7]
            monthly = groups.setdefault(reading["category"], {})
            monthly[month] = monthly.get(month, 0.0) + reading["amount"]
        stats = {}
        for category, monthly_totals in groups.items():
            entries = [
                {"month": month, "amount": amount}
                for month, amount in sorted(monthly_totals.items())
            ]
            recent = entries[-n:]
            stats[category] = {
                "avg": sum(month["amount"] for month in recent) / len(recent),
                "used": len(recent),
                "total": len(entries),
                "last": entries[-1]["amount"],
                "entries": entries,
            }
        return stats

    # ---- the big calculation ----------------------------------------------
    def summary(self):
        d = self.data

        def total(section, tax_kind, entry_kind=None):
            return sum(
                self.amount_of(r) for r in d[section]
                if r.get("type") == tax_kind
                and (entry_kind is None or r.get("kind", BILL) == entry_kind)
                and not (section == "bills" and self.automatic_tax_kind(r))
            )

        pre_inc, post_inc = total("incomes", "pre-tax"), total("incomes", "post-tax")
        pre_sav, post_sav = total("savings", "pre-tax"), total("savings", "post-tax")
        pre_bills, post_bills = total("bills", "pre-tax", BILL), total("bills", "post-tax", BILL)
        pre_deductions = total("bills", "pre-tax", DEDUCTION)
        post_deductions = total("bills", "post-tax", DEDUCTION)
        avg_bills = sum(s["avg"] for s in self.category_stats().values())

        taxable = self.taxable_wages()
        tax = self.monthly_federal_tax()
        social_security_tax = self.monthly_social_security_tax()
        medicare_tax = self.monthly_medicare_tax()
        ohio_tax = self.monthly_ohio_tax()
        centerville_tax = self.monthly_centerville_tax()
        total_tax = tax + social_security_tax + medicare_tax + ohio_tax + centerville_tax
        net_pay = taxable - total_tax + post_inc
        left_over = net_pay - post_deductions - post_bills - avg_bills - post_sav

        biweekly_pre_inc = sum(
            income["amount"] * (13 if income.get("frequency") == INCOME_SALARY else 12) / 26.0
            for income in d["incomes"] if income["type"] == "pre-tax"
        )
        biweekly_post_inc = sum(
            income["amount"] * (13 if income.get("frequency") == INCOME_SALARY else 12) / 26.0
            for income in d["incomes"] if income["type"] == "post-tax"
        )
        biweekly_pre_deductions = sum(
            self.biweekly_amount_of(r, "bills") for r in d["bills"]
            if r.get("kind", BILL) == DEDUCTION and r.get("type") == "pre-tax"
            and not self.automatic_tax_kind(r)
        )
        biweekly_post_deductions = sum(
            self.biweekly_amount_of(r, "bills") for r in d["bills"]
            if r.get("kind", BILL) == DEDUCTION and r.get("type") == "post-tax"
            and not self.automatic_tax_kind(r)
        )
        biweekly_pre_savings = sum(
            self.biweekly_amount_of(r, "savings") for r in d["savings"]
            if r.get("type") == "pre-tax" and self.is_paycheck_savings(r)
        )
        biweekly_post_savings = sum(
            self.biweekly_amount_of(r, "savings") for r in d["savings"]
            if r.get("type") == "post-tax" and self.is_paycheck_savings(r)
        )
        biweekly_taxable = max(
            biweekly_pre_inc - biweekly_pre_deductions - biweekly_pre_savings, 0.0)
        biweekly_tax = self.annual_federal_tax() / 26.0
        biweekly_social_security_tax = self.annual_social_security_tax() / 26.0
        biweekly_medicare_tax = self.annual_medicare_tax() / 26.0
        biweekly_ohio_tax = self.annual_ohio_tax() / 26.0
        biweekly_centerville_tax = self.annual_centerville_tax() / 26.0
        biweekly_total_tax = (
            biweekly_tax + biweekly_social_security_tax + biweekly_medicare_tax
            + biweekly_ohio_tax + biweekly_centerville_tax
        )
        biweekly_net_pay = (
            biweekly_taxable - biweekly_total_tax + biweekly_post_inc)
        biweekly_left_over = (
            biweekly_net_pay - biweekly_post_deductions - biweekly_post_savings)

        return {
            "pre_inc": pre_inc, "post_inc": post_inc, "gross": pre_inc + post_inc,
            "pre_sav": pre_sav, "post_sav": post_sav,
            "pre_bills": pre_bills, "post_bills": post_bills, "avg_bills": avg_bills,
            "pre_deductions": pre_deductions, "post_deductions": post_deductions,
            "taxable": taxable, "tax": tax, "annual_tax": self.annual_federal_tax(),
            "social_security_tax": social_security_tax,
            "annual_social_security_tax": self.annual_social_security_tax(),
            "medicare_tax": medicare_tax,
            "annual_medicare_tax": self.annual_medicare_tax(),
            "fica_wages": self.annual_fica_wages(),
            "ohio_tax": ohio_tax, "annual_ohio_tax": self.annual_ohio_tax(),
            "ohio_taxable": self.annual_ohio_taxable_wages(),
            "centerville_tax": centerville_tax,
            "annual_centerville_tax": self.annual_centerville_tax(),
            "total_tax": total_tax,
            "annual_taxable": max(
                self.annual_taxable_wages()
                - STANDARD_DEDUCTIONS[d["settings"]["filing_status"]], 0.0),
            "filing_status": d["settings"]["filing_status"],
            "ohio_exemptions": d["settings"]["ohio_exemptions"],
            "net_pay": net_pay, "left_over": left_over,
            "biweekly_pre_inc": biweekly_pre_inc, "biweekly_post_inc": biweekly_post_inc,
            "biweekly_gross": biweekly_pre_inc + biweekly_post_inc,
            "biweekly_pre_deductions": biweekly_pre_deductions,
            "biweekly_post_deductions": biweekly_post_deductions,
            "biweekly_pre_sav": biweekly_pre_savings,
            "biweekly_post_sav": biweekly_post_savings,
            "biweekly_taxable": biweekly_taxable,
            "biweekly_tax": biweekly_tax,
            "biweekly_social_security_tax": biweekly_social_security_tax,
            "biweekly_medicare_tax": biweekly_medicare_tax,
            "biweekly_ohio_tax": biweekly_ohio_tax,
            "biweekly_centerville_tax": biweekly_centerville_tax,
            "biweekly_total_tax": biweekly_total_tax,
            "biweekly_net_pay": biweekly_net_pay,
            "biweekly_left_over": biweekly_left_over,
        }


# --------------------------------------------------------------------------
# Reusable tab: a form on top, a table of saved records below
# --------------------------------------------------------------------------
class RecordTab(ttk.Frame):
    def __init__(self, parent, app, section, fields, columns, row_fn, total_fn,
                 hint="", delete_warning=None):
        super().__init__(parent, padding=6)
        self.app, self.section, self.fields = app, section, fields
        self.row_fn, self.total_fn = row_fn, total_fn
        self.delete_warning = delete_warning
        self.widgets, self.label_widgets = {}, {}
        self.editing_id = None

        section_labels = {
            "incomes": ("Add income", "Income records"),
            "bills": ("Add bill or deduction", "Bills and deductions"),
            "savings": ("Add savings item", "Savings plan"),
            "average_bills": ("Add bill reading", "Bill readings"),
        }
        self.form_title, list_title = section_labels.get(section, ("Add new", "Saved entries"))
        self.form = ttk.LabelFrame(self, text=self.form_title, padding=8)
        self.form.pack(fill="x")
        row = 0
        if hint:
            ttk.Label(self.form, text=hint, foreground="#666", wraplength=380,
                      justify="left").grid(row=row, column=0, columnspan=2, sticky="w", pady=(0, 6))
            row += 1
        for f in fields:
            lbl = ttk.Label(self.form, text=f["label"])
            lbl.grid(row=row, column=0, sticky="w", padx=(0, 8), pady=2)
            w = self._make_widget(f)
            w.grid(row=row, column=1, sticky="w", pady=2)
            w.bind("<Return>", lambda _e: self.submit())
            self.label_widgets[f["key"]] = lbl
            self.widgets[f["key"]] = w
            row += 1

        btns = ttk.Frame(self.form)
        btns.grid(row=row, column=0, columnspan=2, pady=(8, 0))
        self.add_btn = ttk.Button(btns, text="Add", command=self.submit)
        self.add_btn.pack(side="left")
        self.cancel_btn = ttk.Button(btns, text="Cancel edit", command=self.end_edit)

        # Table of saved records
        self.list_frame = ttk.LabelFrame(self, text=list_title, padding=4)
        self.list_frame.pack(fill="both", expand=True, pady=(10, 0))
        names = [c[0] for c in columns]
        self.tree = ttk.Treeview(self.list_frame, columns=names, show="headings",
                                 selectmode="extended", height=8)
        for name, width, anchor in columns:
            self.tree.heading(name, text=name)
            self.tree.column(name, width=width, anchor=anchor)
        sb = ttk.Scrollbar(self.list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Delete>", lambda _e: self.delete_selected())
        self.tree.bind("<Double-1>", self._on_double_click)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", pady=(6, 0))
        ttk.Button(bottom, text="Edit selected", command=self.start_edit).pack(side="left")
        ttk.Button(bottom, text="Delete selected", command=self.delete_selected).pack(side="left", padx=6)
        self.total_label = ttk.Label(bottom, font=("TkDefaultFont", 10, "bold"))
        self.total_label.pack(side="right")

    # ---- building the form ------------------------------------------------
    def _make_widget(self, f):
        kind = f["kind"]
        if kind == "choice":
            w = ttk.Combobox(self.form, values=f["values"], state="readonly", width=f.get("width", 26))
            w.set(f["values"][0])
        elif kind == "combo":
            w = ttk.Combobox(self.form, values=[], width=26)
        else:
            w = ttk.Entry(self.form, width=28)
            if kind == "date":
                w.insert(0, date.today().isoformat())
        return w

    def _set_entry(self, key, text):
        w = self.widgets[key]
        w.delete(0, "end")
        w.insert(0, text)

    def _error(self, key, msg):
        label = self.label_widgets[key].cget("text").rstrip(":")
        messagebox.showerror("Check your entry", f"{label}: {msg}")
        self.widgets[key].focus_set()
        return None

    # ---- form <-> record ----------------------------------------------------
    def collect(self):
        """Validate the form and return a record dict, or None if invalid."""
        rec = {}
        for f in self.fields:
            key, kind = f["key"], f["kind"]
            raw = self.widgets[key].get().strip()
            if kind == "money":
                try:
                    val = float(raw.replace("$", "").replace(",", ""))
                except ValueError:
                    return self._error(key, "Please enter a valid number.")
                if val <= 0:
                    return self._error(key, "Amount must be greater than zero.")
            elif kind == "date":
                try:
                    date.fromisoformat(raw)
                except ValueError:
                    return self._error(key, "Use the date format YYYY-MM-DD.")
                val = raw
            else:
                if f.get("required") and not raw:
                    return self._error(key, "This field is required.")
                val = raw
            rec[key] = val
        return rec

    def fill_form(self, rec):
        for f in self.fields:
            key, kind = f["key"], f["kind"]
            val = rec.get(key, "")
            if kind in ("choice", "combo"):
                self.widgets[key].set(val)
            elif kind == "money":
                self._set_entry(key, f"{val:.2f}")
            else:
                self._set_entry(key, str(val))

    def reset_form(self, full=False):
        for f in self.fields:
            w, kind = self.widgets[f["key"]], f["kind"]
            if kind == "date":
                self._set_entry(f["key"], date.today().isoformat())
            elif kind in ("money", "text"):
                w.delete(0, "end")
            elif kind == "combo" and (full or not f.get("keep")):
                w.set("")

    def focus_first(self):
        for f in self.fields:
            if f["kind"] == "money":
                self.widgets[f["key"]].focus_set()
                return

    # ---- add / edit / delete --------------------------------------------------
    def submit(self):
        rec = self.collect()
        if rec is None:
            return
        if self.editing_id:
            self.app.store.update(self.section, self.editing_id, rec)
            self.end_edit()
        else:
            self.app.store.add(self.section, rec)
            self.reset_form()
        self.app.refresh_all()
        self.focus_first()

    def start_edit(self):
        sel = self.tree.selection()
        if len(sel) != 1:
            messagebox.showinfo("Edit", "Select exactly one row to edit.")
            return
        rec = next((r for r in self.app.store.data[self.section] if r["id"] == sel[0]), None)
        if rec is None:
            return
        self.editing_id = rec["id"]
        self.fill_form(rec)
        self.form.config(text="Editing entry")
        self.add_btn.config(text="Save changes")
        self.cancel_btn.pack(side="left", padx=6)

    def end_edit(self):
        was_editing = self.editing_id is not None
        self.editing_id = None
        self.form.config(text=self.form_title)
        self.add_btn.config(text="Add")
        self.cancel_btn.pack_forget()
        self.reset_form(full=was_editing)

    def _on_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell":
            self.start_edit()

    def delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Delete", "Select one or more rows first.")
            return
        msg = f"Delete {len(sel)} selected item(s)?"
        if self.delete_warning:
            extra = self.delete_warning(sel)
            if extra:
                msg += "\n\n" + extra
        if messagebox.askyesno("Delete", msg):
            self.app.store.delete(self.section, sel)
            self.app.refresh_all()

    def refresh(self):
        store = self.app.store
        if self.editing_id and not any(r["id"] == self.editing_id for r in store.data[self.section]):
            self.end_edit()  # the entry being edited was deleted / file changed
        self.tree.delete(*self.tree.get_children())
        for rec in store.data[self.section]:
            self.tree.insert("", "end", iid=rec["id"], values=self.row_fn(rec))
        self.total_label.config(text=self.total_fn(store))


class IncomeTab(RecordTab):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.widgets["frequency"].bind(
            "<<ComboboxSelected>>", lambda _e: self.on_frequency_change())
        self.on_frequency_change()

    def on_frequency_change(self):
        salary = INCOME_FREQUENCIES[self.widgets["frequency"].get()] == INCOME_SALARY
        self.label_widgets["amount"].config(text="Annual salary ($):" if salary else "Monthly amount ($):")

    def collect(self):
        rec = super().collect()
        if rec is None:
            return None
        frequency = INCOME_FREQUENCIES.get(rec["frequency"])
        if frequency is None:
            return self._error("frequency", "Choose a pay type.")
        if frequency == INCOME_SALARY:
            rec["amount"] /= 13.0
        rec["frequency"] = frequency
        return rec

    def fill_form(self, rec):
        record = dict(rec)
        frequency = record.get("frequency", INCOME_MONTHLY)
        record["frequency"] = INCOME_FREQUENCY_LABELS[frequency]
        if frequency == INCOME_SALARY:
            record["amount"] *= 13
        super().fill_form(record)
        self.on_frequency_change()


class AmountModeTab(RecordTab):
    """Bills/deductions and savings. Each entry has:
      * a tax treatment - non-taxable (comes out of gross pay, lowers taxable wages) or post-tax
      * an amount - fixed dollars, or a percentage of an income / of taxable wages
        (recalculated from your CURRENT income, so raises flow through automatically)."""

    def __init__(self, parent, app, section, type_order, columns, row_fn, total_fn, hint=""):
        fields = [
            {"key": "description", "label": "Description:", "kind": "text"},
            {"key": "type", "label": "Tax treatment:", "kind": "choice",
             "values": [TYPE_LABELS[t] for t in type_order]},
            {"key": "mode", "label": "Amount is:", "kind": "choice", "values": [MODE_FIXED, MODE_PERCENT]},
        ]
        if section == "bills":
            fields.append({
                "key": "kind", "label": "Entry type:", "kind": "choice",
                "values": list(ENTRY_KINDS),
            })
        else:
            fields.append({
                "key": "period", "label": "Entered amount is:", "kind": "choice",
                "values": list(PERIODS),
            })
        fields.extend([
            {"key": "value", "label": "Amount ($):", "kind": "text"},
            {"key": "basis", "label": "Percent of:", "kind": "choice", "width": 32,
             "values": [BASIS_GROSS, BASIS_POST]},
        ])
        self.basis_map = {BASIS_GROSS: "pre-tax", BASIS_POST: "post-tax"}
        super().__init__(parent, app, section, fields, columns, row_fn, total_fn, hint=hint)
        self.widgets["mode"].bind("<<ComboboxSelected>>", lambda _e: self.on_mode_change())
        self.widgets["type"].bind("<<ComboboxSelected>>", lambda _e: self._update_basis_choices())
        if section == "bills":
            self.widgets["kind"].bind(
                "<<ComboboxSelected>>", lambda _e: self.on_entry_kind_change())
            self.on_entry_kind_change()
        else:
            self.on_mode_change()

    def current_type(self):
        return LABEL_TO_TYPE[self.widgets["type"].get()]

    def on_mode_change(self):
        percent = self.widgets["mode"].get() == MODE_PERCENT
        if percent:
            amount_label = "Percent (%):"
        elif self.section == "bills":
            entry_kind = ENTRY_KINDS.get(self.widgets["kind"].get(), BILL)
            amount_label = (
                "Per-paycheck amount ($):" if entry_kind == DEDUCTION
                else "Monthly amount ($):"
            )
        else:
            period = PERIODS.get(self.widgets["period"].get(), PERIOD_MONTHLY)
            amount_label = (
                "Per-paycheck amount ($):" if period == PERIOD_PAYCHECK
                else "Monthly amount ($):"
            )
        self.label_widgets["value"].config(text=amount_label)
        self.widgets["basis"].config(state="readonly" if percent else "disabled")

    def on_entry_kind_change(self):
        entry_kind = ENTRY_KINDS.get(self.widgets["kind"].get(), BILL)
        type_widget = self.widgets["type"]
        allowed_types = (
            [TYPE_LABELS["post-tax"]]
            if entry_kind == BILL
            else [TYPE_LABELS["post-tax"], TYPE_LABELS["pre-tax"]]
        )
        type_widget["values"] = allowed_types
        if type_widget.get() not in allowed_types:
            type_widget.set(allowed_types[0])
        self._update_basis_choices()
        self.on_mode_change()

    def _update_basis_choices(self):
        choices = [(BASIS_GROSS, "pre-tax"), (BASIS_POST, "post-tax")]
        # Taxable wages already depend on the non-taxable items, so a non-taxable item
        # can't be a percentage of them (that would be circular).
        if self.current_type() == "post-tax":
            choices.append((BASIS_TAXABLE, "taxable"))
            choices.append((BASIS_AFTER_FEDERAL_FICA_LABEL, BASIS_AFTER_FEDERAL_FICA))
        for inc in self.app.store.data["incomes"]:
            choices.append((f"{inc['source']} ({inc['type']})", f"income:{inc['id']}"))
        self.basis_map = {}
        for label, value in choices:
            if label in self.basis_map:  # two incomes with the same name
                label = f"{label} [{value.split(':')[-1]}]"
            self.basis_map[label] = value
        labels = list(self.basis_map)
        w = self.widgets["basis"]
        w["values"] = labels
        if w.get() not in self.basis_map:
            w.set(labels[0])

    def collect(self):
        desc = self.widgets["description"].get().strip()
        if not desc:
            return self._error("description", "This field is required.")
        percent = self.widgets["mode"].get() == MODE_PERCENT
        raw = self.widgets["value"].get().strip()
        try:
            val = float(raw.replace("$", "").replace(",", "").replace("%", ""))
        except ValueError:
            return self._error("value", "Please enter a valid number.")
        if val <= 0:
            return self._error("value", "Must be greater than zero.")

        rec = {"description": desc, "type": self.current_type()}
        if self.section == "bills":
            entry_kind = ENTRY_KINDS.get(self.widgets["kind"].get())
            if entry_kind is None:
                return self._error("kind", "Choose whether this is a monthly bill or paycheck deduction.")
            rec["kind"] = entry_kind
            rec["period"] = (
                PERIOD_PAYCHECK if entry_kind == DEDUCTION else PERIOD_MONTHLY)
        else:
            rec["period"] = PERIODS.get(self.widgets["period"].get(), PERIOD_MONTHLY)
        if percent:
            if val > 100:
                return self._error("value", "A percentage can't be more than 100.")
            basis = self.basis_map.get(self.widgets["basis"].get())
            if basis is None:
                return self._error("basis", "Pick what this is a percentage of.")
            if basis == "taxable" and rec["type"] == "pre-tax":
                return self._error(
                    "basis", "A non-taxable item can't be a percentage of taxable wages "
                             "(taxable wages already depend on it). Pick gross pay or a specific income.")
            if basis == BASIS_AFTER_FEDERAL_FICA and rec["type"] == "pre-tax":
                return self._error(
                    "basis", "A non-taxable item can't be based on after-tax wages. "
                             "Pick gross pay or a specific income.")
            rec.update(mode="percent", percent=val, basis=basis)
        else:
            rec.update(mode="fixed", amount=val)
        return rec

    def fill_form(self, rec):
        percent = rec.get("mode", "fixed") == "percent"
        self._set_entry("description", rec.get("description", ""))
        self.widgets["type"].set(TYPE_LABELS.get(rec.get("type"), self.widgets["type"].get()))
        self._update_basis_choices()
        self.widgets["mode"].set(MODE_PERCENT if percent else MODE_FIXED)
        if self.section == "bills":
            self.widgets["kind"].set(
                ENTRY_KIND_LABELS.get(rec.get("kind", BILL), ENTRY_KIND_LABELS[BILL]))
            self.on_entry_kind_change()
        else:
            self.widgets["period"].set(
                PERIOD_LABELS.get(rec.get("period", PERIOD_MONTHLY), "Monthly"))
        self.on_mode_change()
        self._set_entry("value", f"{rec['percent']:g}" if percent else f"{rec['amount']:.2f}")
        if percent:
            for label, value in self.basis_map.items():
                if value == rec.get("basis"):
                    self.widgets["basis"].set(label)
                    break

    def reset_form(self, full=False):
        self.widgets["description"].delete(0, "end")
        self.widgets["value"].delete(0, "end")

    def focus_first(self):
        self.widgets["description"].focus_set()

    def refresh(self):
        self._update_basis_choices()
        super().refresh()


class AverageBillsTab(RecordTab):
    """Moving bills: sum entries by month, then average the monthly category totals."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        box = ttk.LabelFrame(self, text="Monthly averages (count toward your budget)", padding=6)
        box.pack(fill="x", pady=(10, 0), before=self.list_frame)
        cols = ("Category", "Monthly average", "Months used", "Latest month total")
        self.stats_tree = ttk.Treeview(box, columns=cols, show="headings", height=5, selectmode="browse")
        for c, w in zip(cols, (130, 105, 85, 125)):
            self.stats_tree.heading(c, text=c)
            self.stats_tree.column(c, width=w, anchor="w" if c == "Category" else "e")
        self.stats_tree.pack(fill="x")

        opts = ttk.Frame(box)
        opts.pack(fill="x", pady=(6, 0))
        ttk.Label(opts, text="Average the last").pack(side="left")
        self.window_var = tk.StringVar(value=str(self.app.store.data["settings"]["avg_window"]))
        self.spin = ttk.Spinbox(opts, from_=1, to=MAX_AVERAGE_MONTHS, width=4,
                                textvariable=self.window_var,
                                command=self.window_changed)
        self.spin.pack(side="left", padx=4)
        ttk.Label(opts, text="months with entries").pack(side="left")
        self.spin.bind("<Return>", lambda _e: self.window_changed())
        self.spin.bind("<FocusOut>", lambda _e: self.window_changed())
        ttk.Button(opts, text="Delete category", command=self.delete_category).pack(side="right")
        self._cat_by_iid = {}

    def window_changed(self):
        current = int(self.app.store.data["settings"]["avg_window"])
        try:
            n = int(float(self.window_var.get()))
        except ValueError:
            n = 0
        if not 1 <= n <= MAX_AVERAGE_MONTHS:
            self.window_var.set(str(current))
            return
        if n != current:
            self.app.store.set_settings(avg_window=n)
            self.app.refresh_all()

    def delete_category(self):
        sel = self.stats_tree.selection()
        if not sel:
            messagebox.showinfo("Delete", "Select a category in the averages table first.")
            return
        cat = self._cat_by_iid[sel[0]]
        if messagebox.askyesno("Delete", f"Delete '{cat}' and all of its readings?"):
            self.app.store.delete_category(cat)
            self.app.refresh_all()

    def refresh(self):
        super().refresh()
        stats = self.app.store.category_stats()
        self.widgets["category"]["values"] = sorted(stats)
        self.window_var.set(str(self.app.store.data["settings"]["avg_window"]))
        self.stats_tree.delete(*self.stats_tree.get_children())
        self._cat_by_iid = {}
        for i, (cat, s) in enumerate(sorted(stats.items())):
            iid = str(i)
            self._cat_by_iid[iid] = cat
            self.stats_tree.insert("", "end", iid=iid, values=(
                cat, money(s["avg"]), f"{s['used']} / {s['total']}", money(s["last"])))


# --------------------------------------------------------------------------
# Summary tab: net pay breakdown + charts
# --------------------------------------------------------------------------
class SummaryTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=6)
        self.app = app
        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=(4, 10))
        view = ttk.Frame(left)
        view.pack(anchor="w", pady=(0, 6))
        ttk.Label(view, text="View:").pack(side="left")
        self.view_var = tk.StringVar(value="monthly")
        ttk.Radiobutton(
            view, text="Monthly budget", variable=self.view_var, value="monthly",
            command=self.refresh,
        ).pack(side="left", padx=(6, 2))
        ttk.Radiobutton(
            view, text="Biweekly paycheck", variable=self.view_var, value="biweekly",
            command=self.refresh,
        ).pack(side="left", padx=2)
        self.text = tk.Label(left, justify="left", anchor="nw", font="TkFixedFont")
        self.text.pack(anchor="nw")

        self.fig = Figure(figsize=(9, 7), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        self.canvas.get_tk_widget().pack(side="right", fill="both", expand=True)

    def refresh(self):
        store = self.app.store
        s = store.summary()
        stats = store.category_stats()
        view = self.view_var.get()
        self._write_text(s, view)
        self._draw_charts(s, stats, view)

    def _write_text(self, s, view):
        def line(label, value):
            return f"{label:<30}{money(value):>14}"

        rule = "-" * 44
        store = self.app.store
        if view == "biweekly":
            get_amount = lambda rec, section: store.biweekly_amount_of(rec, section)
            lines = [
                "BIWEEKLY PAYCHECK (26 checks/year)",
                line("  Gross income", s["biweekly_gross"]),
                "  Pre-tax payroll deductions:",
            ]
            deductions = [
                r for r in store.data["bills"]
                if r.get("kind", BILL) == DEDUCTION and r.get("type") == "pre-tax"
                and not store.automatic_tax_kind(r)
            ]
            if deductions:
                lines.extend(
                    line(f"    {r['description']}", -get_amount(r, "bills"))
                    for r in deductions
                )
            else:
                lines.append("    (none)")
            lines.append("  Pre-tax savings:")
            savings = [
                r for r in store.data["savings"]
                if r.get("type") == "pre-tax" and store.is_paycheck_savings(r)
            ]
            if savings:
                lines.extend(
                    line(f"    {r['description']}", -get_amount(r, "savings"))
                    for r in savings
                )
            else:
                lines.append("    (none)")
            lines.extend([
                rule,
                line("  TAXABLE PAY", s["biweekly_taxable"]),
                line("  Est. federal tax", -s["biweekly_tax"]),
                line("  Est. Social Security", -s["biweekly_social_security_tax"]),
                line("  Est. Medicare", -s["biweekly_medicare_tax"]),
                line("  Est. Ohio tax", -s["biweekly_ohio_tax"]),
                line("  Est. Centerville city tax", -s["biweekly_centerville_tax"]),
                line("  Post-tax income", s["biweekly_post_inc"]),
                rule,
                line("NET PAY (take-home)", s["biweekly_net_pay"]),
                "",
                "AFTER TAKE-HOME (no monthly bills)",
                "  Post-tax payroll deductions:",
            ])
            deductions = [
                r for r in store.data["bills"]
                if r.get("kind", BILL) == DEDUCTION and r.get("type") == "post-tax"
                and not store.automatic_tax_kind(r)
            ]
            if deductions:
                lines.extend(
                    line(f"    {r['description']}", -get_amount(r, "bills"))
                    for r in deductions
                )
            else:
                lines.append("    (none)")
            lines.append("  Post-tax savings:")
            savings = [
                r for r in store.data["savings"]
                if r.get("type") == "post-tax" and store.is_paycheck_savings(r)
            ]
            if savings:
                lines.extend(
                    line(f"    {r['description']}", -get_amount(r, "savings"))
                    for r in savings
                )
            else:
                lines.append("    (none)")
            lines.extend([rule, line("LEFT OVER", s["biweekly_left_over"])])
        else:
            lines = [
                "PAY (monthly budget)",
                line("  Gross pay (taxed income)", s["pre_inc"]),
                line("  Pre-tax payroll deductions", -s["pre_deductions"]),
            ]
            if s["pre_bills"]:
                lines.append(line("  Pre-tax bills", -s["pre_bills"]))
            lines.append("  Pre-tax savings:")
            savings = [r for r in store.data["savings"] if r.get("type") == "pre-tax"]
            if savings:
                lines.extend(
                    line(f"    {r['description']}", -store.amount_of(r))
                    for r in savings
                )
            else:
                lines.append("    (none)")
            lines.extend([
                rule,
                line("  TAXABLE WAGES", s["taxable"]),
                line("  Est. federal income tax", -s["tax"]),
                line("  Est. Social Security", -s["social_security_tax"]),
                line("  Est. Medicare", -s["medicare_tax"]),
                line("  Est. Ohio income tax", -s["ohio_tax"]),
                line("  Est. Centerville city tax", -s["centerville_tax"]),
                line("  Post-tax income", s["post_inc"]),
                rule,
                line("NET PAY (take-home)", s["net_pay"]),
                "",
                "AFTER TAKE-HOME",
                line("  Post-tax payroll deductions", -s["post_deductions"]),
                line("  Post-tax bills", -s["post_bills"]),
                line("  Average bills", -s["avg_bills"]),
                "  Post-tax savings:",
            ])
            savings = [r for r in store.data["savings"] if r.get("type") == "post-tax"]
            if savings:
                lines.extend(
                    line(f"    {r['description']}", -store.amount_of(r))
                    for r in savings
                )
            else:
                lines.append("    (none)")
            lines.extend([rule, line("LEFT OVER", s["left_over"])])
        if view == "biweekly":
            lines.extend([
                "",
                "Roth TSP basis: after federal + Social Security/Medicare, before Ohio/Centerville.",
                "(Monthly bills are intentionally not included in this view.)",
            ])
        elif any(
                rec.get("mode") == "percent"
                and rec.get("basis") == BASIS_AFTER_FEDERAL_FICA
                for rec in store.data["savings"]
        ):
            lines.append(
                "Roth TSP basis: after federal + Social Security/Medicare, before Ohio/Centerville.")
        self.text.config(text="\n".join(lines))

    @staticmethod
    def _pie(ax, labels, values, title):
        pairs = [(l, v) for l, v in zip(labels, values) if v > 0.005]
        ax.set_title(title, fontsize=10)
        if not pairs:
            ax.text(0.5, 0.5, "No data yet", ha="center", va="center", transform=ax.transAxes)
            ax.set_axis_off()
            return
        ax.pie([v for _, v in pairs], labels=[l for l, _ in pairs],
               autopct="%1.0f%%", startangle=90, textprops={"fontsize": 8})

    def _draw_charts(self, s, stats, view):
        fig = self.fig
        fig.clear()
        ax1, ax2, ax3, ax4 = fig.subplots(2, 2).flatten()
        store = self.app.store

        if view == "biweekly":
            gross = s["biweekly_gross"]
            taxable = s["biweekly_taxable"]
            net_pay = s["biweekly_net_pay"]
            total_tax = s["biweekly_total_tax"]
            deductions = s["biweekly_pre_deductions"] + s["biweekly_post_deductions"]
            savings = s["biweekly_pre_sav"] + s["biweekly_post_sav"]
            bills = 0.0
            avg_bills = 0.0
            left_over = s["biweekly_left_over"]
            period_title = "Biweekly paycheck"
        else:
            gross = s["gross"]
            taxable = s["taxable"]
            net_pay = s["net_pay"]
            total_tax = s["total_tax"]
            deductions = s["pre_deductions"] + s["post_deductions"]
            savings = s["pre_sav"] + s["post_sav"]
            bills = s["pre_bills"] + s["post_bills"]
            avg_bills = s["avg_bills"]
            left_over = s["left_over"]
            period_title = "Monthly budget"

        title1 = f"Where your {period_title.lower()} goes"
        if left_over < 0:
            title1 += f"\n(over budget by {money(-left_over)})"
        self._pie(ax1,
                  ["Taxes", "Deductions", "Bills", "Average bills", "Savings", "Left over"],
                  [total_tax, deductions, bills, avg_bills, savings, max(left_over, 0)],
                  title1)

        if view == "biweekly":
            labels = ["Gross", "Taxable", "Net pay", "Deductions", "Savings", "Left over"]
            values = [gross, taxable, net_pay, deductions, savings, left_over]
            colors = [
                "#4C78A8", "#72B7B2", "#54A24B", "#E45756", "#F2B134",
                "#54A24B" if left_over >= 0 else "#B22222",
            ]
        else:
            labels = ["Gross", "Taxable", "Net pay", "Deductions", "Bills", "Savings", "Left over"]
            values = [gross, taxable, net_pay, deductions, bills + avg_bills, savings, left_over]
            colors = [
                "#4C78A8", "#72B7B2", "#54A24B", "#E45756", "#E45756", "#F2B134",
                "#54A24B" if left_over >= 0 else "#B22222",
            ]
        bars = ax2.bar(labels, values, color=colors)
        ax2.bar_label(bars, labels=[money(v) for v in values], fontsize=7, padding=2)
        ax2.set_title(f"{period_title} overview", fontsize=10)
        ax2.tick_params(axis="x", labelsize=8)
        ax2.tick_params(axis="y", labelsize=8)
        ax2.axhline(0, color="#888", linewidth=0.8)

        # 3) Show only the items used in the active summary.
        by_item = {}
        if view == "biweekly":
            for record in store.data["bills"]:
                if (record.get("kind", BILL) == DEDUCTION
                        and not store.automatic_tax_kind(record)):
                    by_item[record["description"]] = (
                        by_item.get(record["description"], 0)
                        + store.biweekly_amount_of(record, "bills")
                    )
            for record in store.data["savings"]:
                if not store.is_paycheck_savings(record):
                    continue
                by_item[record["description"]] = (
                    by_item.get(record["description"], 0)
                    + store.biweekly_amount_of(record, "savings")
                )
            item_title = "Paycheck deductions & savings"
        else:
            for bill in store.data["bills"]:
                if bill.get("kind", BILL) != BILL or store.automatic_tax_kind(bill):
                    continue
                by_item[bill["description"]] = (
                    by_item.get(bill["description"], 0) + store.amount_of(bill))
            for category, stat in stats.items():
                by_item[f"{category} (avg)"] = stat["avg"]
            item_title = "Monthly bills by item"
        self._pie(ax3, list(by_item.keys()), list(by_item.values()), item_title)

        # 4) Average-bill history is monthly, so keep it out of paycheck view.
        if view == "biweekly":
            ax4.set_title("Monthly bill history", fontsize=10)
            ax4.text(
                0.5, 0.5, "Switch to Monthly budget to view bills",
                ha="center", va="center", transform=ax4.transAxes,
            )
            ax4.set_axis_off()
        elif stats:
            ax4.set_title("Monthly totals by category", fontsize=10)
            months = sorted({
                entry["month"]
                for stat in stats.values()
                for entry in stat["entries"]
            })
            month_positions = {month: i + 1 for i, month in enumerate(months)}
            for category, stat in sorted(stats.items()):
                entries = stat["entries"]
                x_values = [month_positions[entry["month"]] for entry in entries]
                y_values = [entry["amount"] for entry in entries]
                line, = ax4.plot(x_values, y_values, marker="o", label=category)
                ax4.axhline(stat["avg"], color=line.get_color(), linestyle="--", alpha=0.5)
            ax4.set_xticks(list(month_positions.values()))
            ax4.set_xticklabels(months, rotation=45, ha="right")
            ax4.set_xlabel("Month totals (dashed = recent monthly average)", fontsize=8)
            ax4.tick_params(labelsize=8)
            ax4.legend(fontsize=8)
        else:
            ax4.set_title("Monthly totals by category", fontsize=10)
            ax4.text(0.5, 0.5, "No monthly bill data yet", ha="center", va="center", transform=ax4.transAxes)
            ax4.set_axis_off()

        fig.tight_layout()
        self.canvas.draw_idle()


# --------------------------------------------------------------------------
# Main application window
# --------------------------------------------------------------------------
class FinanceApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Finance Tracker")
        self.root.geometry("1250x800")
        self.store = Store(FOLDER)
        self.store.on_error = self._save_failed

        self._build_top_bar()
        self._build_tabs()
        self.refresh_all()
        self._warn_if_rows_skipped()

    # ---- layout ---------------------------------------------------------------
    def _build_top_bar(self):
        bar = ttk.Frame(self.root, padding=(10, 8))
        bar.pack(fill="x")

        ttk.Label(bar, text="Federal filing status:").pack(side="left")
        self.filing_status_var = tk.StringVar()
        status = ttk.Combobox(
            bar, textvariable=self.filing_status_var, values=FILING_STATUSES,
            state="readonly", width=27)
        status.pack(side="left", padx=(4, 8))
        ttk.Button(bar, text="Apply", command=self.apply_filing_status).pack(side="left")
        status.bind("<<ComboboxSelected>>", lambda _e: self.apply_filing_status())

        ttk.Label(bar, text="Ohio exemptions (people):").pack(side="left", padx=(8, 2))
        self.ohio_exemptions_var = tk.StringVar()
        exemptions = ttk.Spinbox(
            bar, from_=1, to=10, textvariable=self.ohio_exemptions_var, width=3,
            command=self.apply_ohio_exemptions)
        exemptions.pack(side="left")
        exemptions.bind("<Return>", lambda _e: self.apply_ohio_exemptions())
        exemptions.bind("<FocusOut>", lambda _e: self.apply_ohio_exemptions())

        ttk.Button(bar, text="Save As…", command=self.save_as).pack(side="right")
        ttk.Button(bar, text="Open…", command=self.open_file).pack(side="right", padx=6)
        self.file_label = ttk.Label(bar, foreground="#666")
        self.file_label.pack(side="right", padx=12)

    def _build_tabs(self):
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        right = "e"

        # Income
        self.income_tab = IncomeTab(
            self.nb, self, "incomes",
            fields=[
                {"key": "amount", "label": "Amount:", "kind": "money"},
                {"key": "source", "label": "Source:", "kind": "text", "required": True},
                {"key": "type", "label": "Type:", "kind": "choice", "values": TAX_TYPES},
                {"key": "frequency", "label": "Pay type:", "kind": "choice",
                 "values": list(INCOME_FREQUENCIES)},
            ],
            columns=[("Source", 190, "w"), ("Type", 90, "w"), ("Pay type", 190, "w"),
                     ("Monthly budget", 125, right)],
            row_fn=lambda r: (
                r["source"], r["type"],
                INCOME_FREQUENCY_LABELS.get(r.get("frequency", INCOME_MONTHLY), "Monthly amount"),
                money(r["amount"])),
            total_fn=lambda st: "Monthly budget total: "
            + money(sum(r["amount"] for r in st.data["incomes"])),
            hint="Enter gross pay as pre-tax. Choose annual salary for biweekly pay; the monthly "
                 "budget uses two checks (annual salary / 13), leaving the two extra checks out. "
                 "Post-tax income is not taxed again. "
                 "Got a raise? Select the income and click Edit selected - every percentage-based "
                 "deduction and saving tied to it updates automatically.",
            delete_warning=self._income_delete_warning,
        )

        # Bills / deductions (left) + moving bills (right), together on one tab
        bills_page = ttk.Frame(self.nb, padding=4)
        left = ttk.LabelFrame(bills_page, text="Bills & deductions", padding=4)
        right_box = ttk.LabelFrame(bills_page, text="Moving bills (averages)", padding=4)
        left.pack(side="left", fill="both", expand=True, padx=(0, 4))
        right_box.pack(side="left", fill="both", expand=True, padx=(4, 0))

        self.bill_tab = AmountModeTab(
            left, self, "bills", ["post-tax", "pre-tax"],
            columns=[("Description", 125, "w"), ("Entry type", 125, "w"),
                     ("Tax treatment", 95, "w"), ("Details", 145, "w"),
                     ("Monthly budget", 100, right)],
            row_fn=self._amount_row,
            total_fn=lambda st: "Total: " + money(sum(st.amount_of(r) for r in st.data["bills"])),
            hint="Bills are monthly expenses. Deductions are taken from every paycheck; "
                 "their monthly budget amount uses two paychecks. Deductions can be pre-tax "
                 "(lower taxable wages) or post-tax. "
                 "Federal Tax, State Tax, and Local Tax entries use the automatic estimates "
                 "(Local Tax is treated as Centerville).",
        )
        self.bill_tab.pack(fill="both", expand=True)

        self.avg_tab = AverageBillsTab(
            right_box, self, "average_bills",
            fields=[
                {"key": "category", "label": "Category:", "kind": "combo", "required": True, "keep": True},
                {"key": "amount", "label": "Bill amount:", "kind": "money"},
                {"key": "date", "label": "Date (YYYY-MM-DD):", "kind": "date"},
            ],
            columns=[("Category", 130, "w"), ("Date", 100, "w"), ("Amount", 90, right)],
            row_fn=lambda r: (r["category"], r["date"], money(r["amount"])),
            total_fn=lambda st: "Budgeted monthly total: "
            + money(sum(s["avg"] for s in st.category_stats().values())),
            hint="For changing bills (electric, gas, groceries...), add every charge under the "
                 "same category. Entries are totaled by calendar month, then averaged across the "
                 "last N months with entries.",
        )
        self.avg_tab.pack(fill="both", expand=True)

        # Savings
        self.savings_tab = AmountModeTab(
            self.nb, self, "savings", ["pre-tax", "post-tax"],
            columns=[("Description", 200, "w"), ("Tax treatment", 110, "w"), ("Details", 220, "w"),
                     ("Amount", 110, right)],
            row_fn=self._amount_row,
            total_fn=lambda st: "Total: " + money(sum(st.amount_of(r) for r in st.data["savings"])),
            hint="Non-taxable savings (401k, HSA...) lower your taxable wages; post-tax savings "
                 "(Roth, emergency fund...) come out of take-home. Fixed amount or a percentage "
                 "of an income. You can enter a monthly amount or a per-paycheck amount; "
                 "the monthly budget assumes two checks.",
        )

        self.summary_tab = SummaryTab(self.nb, self)

        self.tabs = [self.income_tab, self.bill_tab, self.avg_tab, self.savings_tab, self.summary_tab]
        self.nb.add(self.income_tab, text="  Income  ")
        self.nb.add(bills_page, text="  Bills / Deductions  ")
        self.nb.add(self.savings_tab, text="  Savings  ")
        self.nb.add(self.summary_tab, text="  Net Pay & Charts  ")

    # ---- helpers for the tabs ---------------------------------------------------
    def _amount_row(self, r):
        st = self.store
        is_bill = "kind" in r
        entry_type = ENTRY_KIND_LABELS.get(r.get("kind"), ENTRY_KIND_LABELS[BILL])
        tax_kind = st.automatic_tax_kind(r)
        if tax_kind:
            details = {
                "federal": "Federal estimate",
                "social_security": "Social Security estimate",
                "medicare": "Medicare estimate",
                "ohio": "Ohio estimate",
                "centerville": "Centerville estimate",
            }[tax_kind]
            if is_bill:
                return (
                    r["description"], entry_type, TYPE_SHORT[r["type"]],
                    details, money(st.amount_of(r)),
                )
            return (r["description"], TYPE_SHORT[r["type"]], details, money(st.amount_of(r)))
        if r.get("mode", "fixed") == "percent":
            details = f"{r['percent']:g}% of {st.basis_text(r['basis'])}"
        else:
            details = "Fixed"
        if is_bill:
            return (
                r["description"], entry_type, TYPE_SHORT[r["type"]],
                details, money(st.amount_of(r)),
            )
        details += " / " + PERIOD_LABELS.get(r.get("period", PERIOD_MONTHLY), "Monthly").lower()
        return (r["description"], TYPE_SHORT[r["type"]], details, money(st.amount_of(r)))

    def _income_delete_warning(self, ids):
        names = self.store.dependents_of_income(ids)
        if not names:
            return ""
        return ("These percentage-based items use it and will drop to $0:\n  • "
                + "\n  • ".join(names))

    # ---- refresh / settings -----------------------------------------------------
    def refresh_all(self):
        self.filing_status_var.set(self.store.data["settings"]["filing_status"])
        self.ohio_exemptions_var.set(str(self.store.data["settings"]["ohio_exemptions"]))
        path = self.store.path
        self.file_label.config(
            text=f"File: {os.path.basename(path)}" if path
            else "File: (none yet - finance_data.csv is created on your first entry)")
        for tab in self.tabs:
            tab.refresh()

    def apply_filing_status(self):
        status = self.filing_status_var.get()
        if status not in FILING_STATUSES:
            messagebox.showerror("Filing status", "Choose a valid federal filing status.")
            self.filing_status_var.set(self.store.data["settings"]["filing_status"])
            return
        if status != self.store.data["settings"]["filing_status"]:
            self.store.set_settings(filing_status=status)
            self.refresh_all()

    def apply_ohio_exemptions(self):
        current = self.store.data["settings"]["ohio_exemptions"]
        try:
            exemptions = int(self.ohio_exemptions_var.get())
            if not 1 <= exemptions <= 10:
                raise ValueError
        except ValueError:
            messagebox.showerror("Ohio exemptions", "Enter a number from 1 to 10.")
            self.ohio_exemptions_var.set(str(current))
            return
        if exemptions != current:
            self.store.set_settings(ohio_exemptions=exemptions)
            self.refresh_all()

    # ---- files ----------------------------------------------------------------------
    def _save_failed(self, exc):
        messagebox.showerror(
            "Couldn't save",
            f"Your latest change was NOT saved:\n{exc}\n\n"
            "If the CSV is open in Excel or another program, close it and make the change again.")

    def _warn_if_rows_skipped(self):
        if self.store.skipped:
            messagebox.showwarning(
                "Some rows were skipped",
                f"{self.store.skipped} row(s) in {os.path.basename(self.store.path)} couldn't be read "
                "and were skipped. They will be dropped the next time the file is saved.")

    def open_file(self):
        path = filedialog.askopenfilename(
            initialdir=self.store.folder, title="Open a Finance Tracker CSV",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.store.open(path)
        except (OSError, ValueError, csv.Error):
            messagebox.showerror(
                "Open", "That file isn't a Finance Tracker CSV.\nIt needs these columns: "
                + ", ".join(LEGACY_CSV_FIELDS))
            return
        self.refresh_all()
        self._warn_if_rows_skipped()

    def save_as(self):
        path = filedialog.asksaveasfilename(
            initialdir=self.store.folder, title="Save a copy as",
            initialfile=f"finance_{date.today().isoformat()}.csv",
            defaultextension=".csv", filetypes=[("CSV files", "*.csv")])
        if not path:
            return
        self.store.save_as(path)
        self.refresh_all()


def main():
    root = tk.Tk()
    FinanceApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
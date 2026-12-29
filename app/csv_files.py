"""Save to and open the CSV files kept on the server, in data/csv/.

The format is the one used by the original desktop app (finances.py).
"""

import csv
import io
import math
import os
import re
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.budget import BASIS_LABELS, automatic_tax, load_budget
from app.config import CSV_DIR
from app.errors import InvalidInputError, NotFoundError
from app.locations import CUSTOM_PLACE, MAX_LOCAL_RATE, STATES, find_place
from app.models import Bill, Charge, Income, Saving, Settings
from app.settings import MAX_AVERAGE_MONTHS, MAX_EXEMPTIONS, get_settings
from app.taxes import FILING_STATUSES

REQUIRED_FIELDS = ["section", "name", "type", "mode", "value", "basis", "date", "id"]
FIELDS = [*REQUIRED_FIELDS, "frequency", "period", "kind"]

# The desktop app skips the settings it doesn't know.
SETTINGS = ("filing_status", "ohio_exemptions", "avg_window", "state", "place", "local_rate")
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.()-]{0,79}")
MAX_FILE_BYTES = 5_000_000


# --- Files ---


def list_files() -> list[dict]:
    """Newest first. Links are left out, so nothing outside the folder can be opened."""
    if not CSV_DIR.is_dir():
        return []
    files = [
        {"name": path.name, "modified": datetime.fromtimestamp(path.stat().st_mtime, UTC)}
        for path in CSV_DIR.iterdir()
        if path.suffix.lower() == ".csv" and path.is_file() and not path.is_symlink()
    ]
    return sorted(files, key=lambda file: file["modified"], reverse=True)


def save_file(db: Session, name: str, overwrite: bool = False) -> dict:
    name = name.strip()
    if name.lower().endswith(".csv"):
        name = name[:-4].rstrip()
    if not FILE_NAME.fullmatch(name):
        raise InvalidInputError(
            "Use letters, numbers, spaces, dots, dashes or brackets in the file name (up to 80)."
        )
    path = CSV_DIR / f"{name}.csv"
    if path.is_symlink() or (path.exists() and not overwrite):
        raise InvalidInputError(f"{path.name} already exists.")

    text = export_csv(db)
    CSV_DIR.mkdir(parents=True, exist_ok=True)
    # Written beside the target and then swapped in, so a crash can't leave half a file.
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="", dir=CSV_DIR, suffix=".tmp", delete=False
    ) as out:
        out.write(text)
    os.replace(out.name, path)
    return {"name": path.name, "modified": datetime.fromtimestamp(path.stat().st_mtime, UTC)}


def load_file(db: Session, name: str) -> dict:
    # Only names from the list are accepted, so a path can't be passed in.
    if name not in [file["name"] for file in list_files()]:
        raise NotFoundError("That file isn't on the Pi any more.")
    return import_csv(db, _read(CSV_DIR / name))


def _read(path: Path) -> str:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise InvalidInputError("That file is too big to be a Finance Tracker CSV.")
    data = path.read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # what Excel on Windows writes


# --- Writing the format ---


def export_csv(db: Session) -> str:
    budget = load_budget(db)
    settings = budget.settings
    out = io.StringIO()
    writer = csv.DictWriter(out, FIELDS, restval="", lineterminator="\n")
    writer.writeheader()
    for key in SETTINGS:
        writer.writerow({"section": "setting", "name": key, "value": getattr(settings, key)})
    for income in budget.incomes:
        writer.writerow(
            {
                "section": "income",
                "name": income.name,
                "type": income.tax_type,
                "mode": "fixed",
                "value": income.amount,
                "date": income.date,
                "id": f"i{income.id}",
                "frequency": income.frequency,
            }
        )
    for section, entries in (("bill", budget.bills), ("savings", budget.savings)):
        for entry in entries:
            basis = entry.basis or ""
            if basis == "income":
                basis = f"income:i{entry.basis_income_id or 'removed'}"
            row = {
                "section": section,
                "name": entry.name,
                "type": entry.tax_type,
                "mode": entry.mode,
                "value": entry.value,
                "basis": basis,
                "date": entry.date,
                "id": f"{section[0]}{entry.id}",
            }
            if section == "bill":
                row["kind"] = entry.kind
                row["period"] = "per_paycheck" if entry.kind == "deduction" else "monthly"
            else:
                row["period"] = entry.period
            writer.writerow(row)
    for charge in budget.charges:
        writer.writerow(
            {
                "section": "average_bill",
                "name": charge.category,
                "mode": "fixed",
                "value": charge.amount,
                "date": charge.date,
                "id": f"c{charge.id}",
                "period": "monthly",
            }
        )
    return out.getvalue()


# --- Reading the format ---


def import_csv(db: Session, text: str) -> dict:
    """Replace everything with the contents of a CSV, or change nothing if it isn't usable."""
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff"), newline=""))
    if not set(REQUIRED_FIELDS) <= set(reader.fieldnames or []):
        raise InvalidInputError(
            "That isn't a Finance Tracker CSV. It needs these columns: "
            + ", ".join(REQUIRED_FIELDS)
        )

    settings = {}
    records = []
    income_by_csv_id = {}
    entries_by_income = []  # linked last, because an income may come after its percentages
    skipped = []
    try:
        for raw in reader:
            row = {key: (raw.get(key) or "").strip() for key in FIELDS}
            if not any(row.values()):
                continue
            try:
                if row["section"].lower() == "setting":
                    settings.update(_parse_setting(row))
                    continue
                record = _parse_record(row)
            except ValueError:
                skipped.append(reader.line_num)
                continue
            records.append(record)
            if isinstance(record, Income) and row["id"]:
                income_by_csv_id.setdefault(row["id"], record)
            if getattr(record, "basis", None) == "income":
                entries_by_income.append((record, row["basis"].split(":", 1)[1]))
    except csv.Error as exc:
        raise InvalidInputError(f"That CSV couldn't be read: {exc}") from exc
    if not records:
        raise InvalidInputError("That file has no entries that can be read. Nothing was changed.")

    location = _location(settings, get_settings(db))
    for model in (Bill, Saving, Charge, Income, Settings):
        db.query(model).delete()
    # The old rows are gone from the database, so the session must forget them too.
    db.expunge_all()
    db.add(Settings(id=1, **{**settings, **location}))
    db.add_all(records)
    db.flush()  # gives the incomes their ids
    for entry, csv_id in entries_by_income:
        income = income_by_csv_id.get(csv_id)
        entry.basis_income_id = income.id if income else None
    db.commit()
    return {"imported": len(records), "skipped_lines": skipped}


def _location(settings: dict, current: Settings) -> dict:
    """The file's state and city. Files without one, or with a bad one, keep the current choice."""
    keys = ("state", "place", "local_rate")
    kept = {key: getattr(current, key) for key in keys}
    if "state" not in settings or "place" not in settings:
        return kept
    try:
        find_place(settings["state"], settings["place"])
    except InvalidInputError:
        return kept
    rate = settings.get("local_rate", 0.0) if settings["place"] == CUSTOM_PLACE else 0.0
    return {"state": settings["state"], "place": settings["place"], "local_rate": rate}


def _choice(value: str, *allowed: str) -> str:
    if value not in allowed:
        raise ValueError(f"unexpected value {value!r}")
    return value


def _parse_setting(row: dict) -> dict:
    key, value = row["name"], row["value"]
    if key == "filing_status":
        return {key: _choice(value, *FILING_STATUSES)}
    if key == "state":
        return {key: _choice(value, *STATES)}
    if key == "place":
        return {key: value}
    if key not in SETTINGS:
        return {}
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("not a number")
    if key == "local_rate":
        if not 0 <= number <= MAX_LOCAL_RATE:
            raise ValueError("bad local rate")
        return {key: number}
    if key == "avg_window":
        return {key: min(MAX_AVERAGE_MONTHS, max(1, int(number)))}
    if not 1 <= int(number) <= MAX_EXEMPTIONS:
        raise ValueError("bad exemption count")
    return {key: int(number)}


def _parse_record(row: dict) -> Income | Bill | Saving | Charge:
    section = _choice(row["section"].lower(), "income", "bill", "savings", "average_bill")
    name = row["name"]
    value = float(row["value"].replace("$", "").replace(",", ""))
    if not name or not math.isfinite(value) or value <= 0:
        raise ValueError("missing name or amount")
    try:
        when = date.fromisoformat(row["date"])
    except ValueError:
        when = date.today()

    if section == "average_bill":
        return Charge(category=name, amount=value, date=when)

    tax_type = _choice(row["type"].lower(), "pre-tax", "post-tax")
    if section == "income":
        frequency = _choice(row["frequency"] or "monthly", "monthly", "salary")
        return Income(name=name, tax_type=tax_type, frequency=frequency, amount=value, date=when)

    mode = _choice(row["mode"].lower() or "fixed", "fixed", "percent")
    period = _choice(row["period"].lower() or "monthly", "monthly", "per_paycheck")
    common = {"name": name, "tax_type": tax_type, "mode": mode, "date": when}
    if mode == "percent":
        if value > 100:
            raise ValueError("percent over 100")
        common["basis"] = _parse_basis(row["basis"] or "pre-tax", tax_type)

    if section == "savings":
        return Saving(**common, period=period, value=value)

    is_tax = automatic_tax(name, tax_type, mode) is not None
    kind = row["kind"].lower()
    if not kind:  # files from before bills and deductions were separate
        looks_withheld = period == "per_paycheck" or tax_type == "pre-tax" or is_tax
        kind = "deduction" if looks_withheld else "bill"
    _choice(kind, "bill", "deduction")
    if mode == "fixed":  # older files could hold a monthly deduction or a per-paycheck bill
        if kind == "deduction" and period == "monthly" and not is_tax:
            value /= 2
        if kind == "bill" and period == "per_paycheck":
            value *= 2
    return Bill(**common, kind=kind, value=value)


def _parse_basis(basis: str, tax_type: str) -> str:
    if basis.startswith("income:"):
        return "income"
    _choice(basis, *BASIS_LABELS)
    if tax_type == "pre-tax" and basis in ("taxable", "after_federal_fica"):
        raise ValueError("circular percentage")
    return basis

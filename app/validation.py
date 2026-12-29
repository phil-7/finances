"""Checks shared by more than one feature."""

import math

from sqlalchemy.orm import Session

from app.budget import AFTER_FEDERAL_FICA, INCOME, PRE_TAX, TAXABLE
from app.errors import InvalidInputError
from app.models import Income


def clean_name(name: str, label: str = "Name") -> str:
    name = " ".join(name.split())
    if not name:
        raise InvalidInputError(f"{label} cannot be empty.")
    return name


def check_amount(amount: float) -> float:
    if not math.isfinite(amount) or amount <= 0:
        raise InvalidInputError("Amount must be greater than zero.")
    return amount


def clean_entry(db: Session, fields: dict) -> dict:
    """Check the fields bills and savings share, and drop the basis from fixed amounts."""
    fields = {**fields, "name": clean_name(fields["name"])}
    check_amount(fields["value"])
    if fields["mode"] == "fixed":
        return {**fields, "basis": None, "basis_income_id": None}

    if fields["value"] > 100:
        raise InvalidInputError("A percentage can't be more than 100.")
    basis = fields["basis"]
    if basis is None:
        raise InvalidInputError("Pick what this is a percentage of.")
    if fields["tax_type"] == PRE_TAX and basis in (TAXABLE, AFTER_FEDERAL_FICA):
        raise InvalidInputError(
            "A pre-tax entry can't be a percentage of taxable or after-tax wages, because those "
            "already depend on it. Pick gross pay or a specific income."
        )
    if basis != INCOME:
        return {**fields, "basis_income_id": None}
    if fields["basis_income_id"] is None or db.get(Income, fields["basis_income_id"]) is None:
        raise InvalidInputError("Pick which income this is a percentage of.")
    return fields

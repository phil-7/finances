"""Moving bills: charges that vary, budgeted as a monthly average per category."""

from sqlalchemy.orm import Session

from app.errors import NotFoundError
from app.models import Charge
from app.validation import check_amount, clean_name


def _clean(fields: dict) -> dict:
    check_amount(fields["amount"])
    return {**fields, "category": clean_name(fields["category"], "Category")}


def list_charges(db: Session) -> list[Charge]:
    return db.query(Charge).order_by(Charge.date.desc(), Charge.id.desc()).all()


def get_charge(db: Session, charge_id: int) -> Charge:
    charge = db.get(Charge, charge_id)
    if charge is None:
        raise NotFoundError(f"Charge {charge_id} not found")
    return charge


def create_charge(db: Session, fields: dict) -> Charge:
    charge = Charge(**_clean(fields))
    db.add(charge)
    db.commit()
    return charge


def update_charge(db: Session, charge_id: int, fields: dict) -> Charge:
    charge = get_charge(db, charge_id)
    for key, value in _clean(fields).items():
        setattr(charge, key, value)
    db.commit()
    return charge


def delete_charge(db: Session, charge_id: int) -> None:
    db.delete(get_charge(db, charge_id))
    db.commit()

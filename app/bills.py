from sqlalchemy.orm import Session

from app.budget import Budget, load_budget
from app.errors import InvalidInputError, NotFoundError
from app.models import Bill
from app.validation import clean_entry


def _view(budget: Budget, bill: Bill) -> dict:
    return {
        "id": bill.id,
        "name": bill.name,
        "kind": bill.kind,
        "tax_type": bill.tax_type,
        "mode": bill.mode,
        "value": bill.value,
        "basis": bill.basis,
        "basis_income_id": bill.basis_income_id,
        "details": budget.details(bill),
        "monthly_amount": budget.monthly_amount(bill),
    }


def _clean(db: Session, fields: dict) -> dict:
    if fields["kind"] == "bill" and fields["tax_type"] == "pre-tax":
        raise InvalidInputError("Only paycheck deductions can be pre-tax.")
    return clean_entry(db, fields)


def list_bills(db: Session) -> list[dict]:
    budget = load_budget(db)
    return [_view(budget, bill) for bill in budget.bills]


def get_bill(db: Session, bill_id: int) -> Bill:
    bill = db.get(Bill, bill_id)
    if bill is None:
        raise NotFoundError(f"Bill {bill_id} not found")
    return bill


def create_bill(db: Session, fields: dict) -> dict:
    bill = Bill(**_clean(db, fields))
    db.add(bill)
    db.commit()
    return _view(load_budget(db), bill)


def update_bill(db: Session, bill_id: int, fields: dict) -> dict:
    bill = get_bill(db, bill_id)
    for key, value in _clean(db, fields).items():
        setattr(bill, key, value)
    db.commit()
    return _view(load_budget(db), bill)


def delete_bill(db: Session, bill_id: int) -> None:
    db.delete(get_bill(db, bill_id))
    db.commit()

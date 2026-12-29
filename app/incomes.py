from sqlalchemy.orm import Session

from app.budget import Budget, load_budget
from app.errors import NotFoundError
from app.models import Income
from app.validation import check_amount, clean_name


def _view(budget: Budget, income: Income) -> dict:
    return {
        "id": income.id,
        "name": income.name,
        "tax_type": income.tax_type,
        "frequency": income.frequency,
        "amount": income.amount,
        "monthly_amount": budget.monthly_income(income),
        "used_by": budget.used_by(income),
    }


def _clean(fields: dict) -> dict:
    check_amount(fields["amount"])
    return {**fields, "name": clean_name(fields["name"])}


def list_incomes(db: Session) -> list[dict]:
    budget = load_budget(db)
    return [_view(budget, income) for income in budget.incomes]


def get_income(db: Session, income_id: int) -> Income:
    income = db.get(Income, income_id)
    if income is None:
        raise NotFoundError(f"Income {income_id} not found")
    return income


def create_income(db: Session, fields: dict) -> dict:
    income = Income(**_clean(fields))
    db.add(income)
    db.commit()
    return _view(load_budget(db), income)


def update_income(db: Session, income_id: int, fields: dict) -> dict:
    income = get_income(db, income_id)
    for key, value in _clean(fields).items():
        setattr(income, key, value)
    db.commit()
    return _view(load_budget(db), income)


def delete_income(db: Session, income_id: int) -> None:
    db.delete(get_income(db, income_id))
    db.commit()

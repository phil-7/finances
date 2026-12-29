from sqlalchemy.orm import Session

from app.budget import Budget, load_budget
from app.errors import NotFoundError
from app.models import Saving
from app.validation import clean_entry


def _view(budget: Budget, saving: Saving) -> dict:
    return {
        "id": saving.id,
        "name": saving.name,
        "period": saving.period,
        "tax_type": saving.tax_type,
        "mode": saving.mode,
        "value": saving.value,
        "basis": saving.basis,
        "basis_income_id": saving.basis_income_id,
        "details": budget.details(saving),
        "monthly_amount": budget.monthly_amount(saving),
    }


def list_savings(db: Session) -> list[dict]:
    budget = load_budget(db)
    return [_view(budget, saving) for saving in budget.savings]


def get_saving(db: Session, saving_id: int) -> Saving:
    saving = db.get(Saving, saving_id)
    if saving is None:
        raise NotFoundError(f"Saving {saving_id} not found")
    return saving


def create_saving(db: Session, fields: dict) -> dict:
    saving = Saving(**clean_entry(db, fields))
    db.add(saving)
    db.commit()
    return _view(load_budget(db), saving)


def update_saving(db: Session, saving_id: int, fields: dict) -> dict:
    saving = get_saving(db, saving_id)
    for key, value in clean_entry(db, fields).items():
        setattr(saving, key, value)
    db.commit()
    return _view(load_budget(db), saving)


def delete_saving(db: Session, saving_id: int) -> None:
    db.delete(get_saving(db, saving_id))
    db.commit()

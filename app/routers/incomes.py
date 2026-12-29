from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import incomes
from app.database import get_db
from app.schemas import IncomeOut, IncomeWrite

router = APIRouter(prefix="/api/incomes", tags=["incomes"])


@router.get("", response_model=list[IncomeOut])
def list_incomes(db: Session = Depends(get_db)):
    return incomes.list_incomes(db)


@router.post("", response_model=IncomeOut, status_code=201)
def create_income(payload: IncomeWrite, db: Session = Depends(get_db)):
    return incomes.create_income(db, payload.model_dump())


@router.put("/{income_id}", response_model=IncomeOut)
def update_income(income_id: int, payload: IncomeWrite, db: Session = Depends(get_db)):
    return incomes.update_income(db, income_id, payload.model_dump())


@router.delete("/{income_id}", status_code=204)
def delete_income(income_id: int, db: Session = Depends(get_db)):
    incomes.delete_income(db, income_id)

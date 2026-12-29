from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import savings
from app.database import get_db
from app.schemas import SavingOut, SavingWrite

router = APIRouter(prefix="/api/savings", tags=["savings"])


@router.get("", response_model=list[SavingOut])
def list_savings(db: Session = Depends(get_db)):
    return savings.list_savings(db)


@router.post("", response_model=SavingOut, status_code=201)
def create_saving(payload: SavingWrite, db: Session = Depends(get_db)):
    return savings.create_saving(db, payload.model_dump())


@router.put("/{saving_id}", response_model=SavingOut)
def update_saving(saving_id: int, payload: SavingWrite, db: Session = Depends(get_db)):
    return savings.update_saving(db, saving_id, payload.model_dump())


@router.delete("/{saving_id}", status_code=204)
def delete_saving(saving_id: int, db: Session = Depends(get_db)):
    savings.delete_saving(db, saving_id)

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import charges
from app.database import get_db
from app.schemas import ChargeOut, ChargeWrite

router = APIRouter(prefix="/api/charges", tags=["charges"])


@router.get("", response_model=list[ChargeOut])
def list_charges(db: Session = Depends(get_db)):
    return charges.list_charges(db)


@router.post("", response_model=ChargeOut, status_code=201)
def create_charge(payload: ChargeWrite, db: Session = Depends(get_db)):
    return charges.create_charge(db, payload.model_dump())


@router.put("/{charge_id}", response_model=ChargeOut)
def update_charge(charge_id: int, payload: ChargeWrite, db: Session = Depends(get_db)):
    return charges.update_charge(db, charge_id, payload.model_dump())


@router.delete("/{charge_id}", status_code=204)
def delete_charge(charge_id: int, db: Session = Depends(get_db)):
    charges.delete_charge(db, charge_id)

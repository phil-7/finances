from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import bills
from app.database import get_db
from app.schemas import BillOut, BillWrite

router = APIRouter(prefix="/api/bills", tags=["bills"])


@router.get("", response_model=list[BillOut])
def list_bills(db: Session = Depends(get_db)):
    return bills.list_bills(db)


@router.post("", response_model=BillOut, status_code=201)
def create_bill(payload: BillWrite, db: Session = Depends(get_db)):
    return bills.create_bill(db, payload.model_dump())


@router.put("/{bill_id}", response_model=BillOut)
def update_bill(bill_id: int, payload: BillWrite, db: Session = Depends(get_db)):
    return bills.update_bill(db, bill_id, payload.model_dump())


@router.delete("/{bill_id}", status_code=204)
def delete_bill(bill_id: int, db: Session = Depends(get_db)):
    bills.delete_bill(db, bill_id)

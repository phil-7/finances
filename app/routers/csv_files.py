from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import csv_files
from app.database import get_db
from app.schemas import CsvFileOut, CsvLoad, CsvSave, ImportOut

router = APIRouter(prefix="/api/csv", tags=["csv"])


@router.get("", response_model=list[CsvFileOut])
def list_files():
    return csv_files.list_files()


@router.post("", response_model=CsvFileOut, status_code=201)
def save_file(payload: CsvSave, db: Session = Depends(get_db)):
    return csv_files.save_file(db, payload.name, payload.overwrite)


@router.post("/load", response_model=ImportOut)
def load_file(payload: CsvLoad, db: Session = Depends(get_db)):
    return csv_files.load_file(db, payload.name)

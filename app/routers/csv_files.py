from datetime import date

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app import csv_files
from app.database import get_db
from app.schemas import CsvImport, ImportOut

router = APIRouter(prefix="/api/csv", tags=["csv"])


@router.get("")
def export_csv(db: Session = Depends(get_db)):
    filename = f"finances_{date.today().isoformat()}.csv"
    return Response(
        csv_files.export_csv(db),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("", response_model=ImportOut)
def import_csv(payload: CsvImport, db: Session = Depends(get_db)):
    return csv_files.import_csv(db, payload.csv)

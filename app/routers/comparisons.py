from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import comparisons
from app.database import get_db
from app.schemas import ComparisonOut, ComparisonsOut, ComparisonWrite

router = APIRouter(prefix="/api/comparisons", tags=["comparisons"])


@router.get("", response_model=ComparisonsOut)
def list_comparisons(db: Session = Depends(get_db)):
    return comparisons.list_comparisons(db)


@router.post("", response_model=ComparisonOut, status_code=201)
def create_comparison(payload: ComparisonWrite, db: Session = Depends(get_db)):
    return comparisons.create_comparison(db, payload.model_dump())


@router.put("/{comparison_id}", response_model=ComparisonOut)
def update_comparison(comparison_id: int, payload: ComparisonWrite, db: Session = Depends(get_db)):
    return comparisons.update_comparison(db, comparison_id, payload.model_dump())


@router.delete("/{comparison_id}", status_code=204)
def delete_comparison(comparison_id: int, db: Session = Depends(get_db)):
    comparisons.delete_comparison(db, comparison_id)

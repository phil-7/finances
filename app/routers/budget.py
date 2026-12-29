from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import budget
from app.database import get_db

router = APIRouter(prefix="/api/summary", tags=["summary"])


@router.get("")
def get_summary(db: Session = Depends(get_db)):
    return budget.summary(db)

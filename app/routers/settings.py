from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import settings
from app.database import get_db
from app.schemas import SettingsOut, SettingsWrite

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)):
    return settings.get_settings(db)


@router.put("", response_model=SettingsOut)
def update_settings(payload: SettingsWrite, db: Session = Depends(get_db)):
    return settings.update_settings(db, **payload.model_dump())

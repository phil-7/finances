from fastapi import APIRouter

from app import locations
from app.schemas import PlaceOut, StateOut

router = APIRouter(prefix="/api/locations", tags=["locations"])


@router.get("", response_model=list[StateOut])
def list_states():
    return locations.list_states()


@router.get("/{state}", response_model=list[PlaceOut])
def list_places(state: str):
    return locations.list_places(state)

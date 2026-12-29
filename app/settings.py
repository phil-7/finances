from sqlalchemy.orm import Session

from app.errors import InvalidInputError
from app.locations import MAX_LOCAL_RATE, NO_PLACE, STATES, find_place
from app.models import Settings
from app.taxes import FILING_STATUSES

MAX_EXEMPTIONS = 10
MAX_AVERAGE_MONTHS = 12


def get_settings(db: Session) -> Settings:
    settings = db.get(Settings, 1)
    if settings is None:
        settings = Settings(id=1)
        db.add(settings)
        db.commit()
    return settings


def update_settings(
    db: Session,
    filing_status: str | None = None,
    ohio_exemptions: int | None = None,
    avg_window: int | None = None,
    state: str | None = None,
    place: str | None = None,
    local_rate: float | None = None,
) -> Settings:
    """Change only the settings that are given. A new state without a city has no local tax."""
    settings = get_settings(db)
    if filing_status is not None and filing_status not in FILING_STATUSES:
        raise InvalidInputError("Choose a valid filing status.")
    if ohio_exemptions is not None and not 1 <= ohio_exemptions <= MAX_EXEMPTIONS:
        raise InvalidInputError(f"People on the return must be from 1 to {MAX_EXEMPTIONS}.")
    if avg_window is not None and not 1 <= avg_window <= MAX_AVERAGE_MONTHS:
        raise InvalidInputError(f"Average between 1 and {MAX_AVERAGE_MONTHS} months.")
    if local_rate is not None and not 0 <= local_rate <= MAX_LOCAL_RATE:
        raise InvalidInputError(f"The local tax rate must be from 0% to {MAX_LOCAL_RATE}%.")
    if state is not None and state not in STATES:
        raise InvalidInputError("Choose a valid state.")
    if state is not None and state != settings.state and place is None:
        place = NO_PLACE
    if place is not None:
        find_place(state or settings.state, place)

    changes = {
        "filing_status": filing_status,
        "ohio_exemptions": ohio_exemptions,
        "avg_window": avg_window,
        "state": state,
        "place": place,
        "local_rate": local_rate,
    }
    for name, value in changes.items():
        if value is not None:
            setattr(settings, name, value)
    db.commit()
    return settings

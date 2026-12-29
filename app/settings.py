from sqlalchemy.orm import Session

from app.errors import InvalidInputError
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
) -> Settings:
    """Change only the settings that are given."""
    if filing_status is not None and filing_status not in FILING_STATUSES:
        raise InvalidInputError("Choose a valid filing status.")
    if ohio_exemptions is not None and not 1 <= ohio_exemptions <= MAX_EXEMPTIONS:
        raise InvalidInputError(f"Ohio exemptions must be from 1 to {MAX_EXEMPTIONS}.")
    if avg_window is not None and not 1 <= avg_window <= MAX_AVERAGE_MONTHS:
        raise InvalidInputError(f"Average between 1 and {MAX_AVERAGE_MONTHS} months.")

    settings = get_settings(db)
    if filing_status is not None:
        settings.filing_status = filing_status
    if ohio_exemptions is not None:
        settings.ohio_exemptions = ohio_exemptions
    if avg_window is not None:
        settings.avg_window = avg_window
    db.commit()
    return settings

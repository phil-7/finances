"""Which states and cities can be chosen, and the income tax each one charges.

The figures are in tax_data/. An entry's `year` is the year its rate was published for.
"""

import json
import math

from app.config import BASE_DIR
from app.errors import InvalidInputError, NotFoundError
from app.taxes import TAX_YEAR

DATA = BASE_DIR / "app" / "tax_data"
STATES = json.loads((DATA / "states.json").read_text(encoding="utf-8"))
_PLACES = json.loads((DATA / "places.json").read_text(encoding="utf-8"))

DEFAULT_STATE, DEFAULT_PLACE = "OH", "centerville-greene-montgomery-county"
# Two choices every state has: no local tax, and a rate typed in by hand.
NO_PLACE, CUSTOM_PLACE = "none", "custom"
MAX_LOCAL_RATE = 10


def list_states() -> list[dict]:
    return [{"code": code, "name": state["name"]} for code, state in STATES.items()]


def list_places(state: str) -> list[dict]:
    if state not in STATES:
        raise NotFoundError("That state doesn't exist.")
    return [
        {"id": place["id"], "name": place["name"], "rate": _describe(place)}
        for place in _PLACES.get(state, [])
    ]


def find_place(state: str, place_id: str, custom_rate: float = 0.0) -> dict:
    if place_id == NO_PLACE:
        return {"name": "No local income tax", "rate": 0, "year": TAX_YEAR}
    if place_id == CUSTOM_PLACE:
        return {"name": "Other city", "rate": custom_rate, "year": TAX_YEAR}
    place = next((p for p in _PLACES.get(state, []) if p["id"] == place_id), None)
    if place is None:
        raise InvalidInputError("Choose a city from the list for that state.")
    return place


def check_local_rate(rate: float) -> float:
    if not math.isfinite(rate) or not 0 <= rate <= MAX_LOCAL_RATE:
        raise InvalidInputError(f"The local tax rate must be from 0% to {MAX_LOCAL_RATE}%.")
    return rate


def _describe(place: dict) -> str:
    if "annual" in place:
        return f"${place['annual']:g} a year"
    if "parts" in place:
        return " + ".join(f"{part[0]:g}%" for part in place["parts"])
    if table := place.get("brackets") or place.get("whole_rate"):
        rows = table["Single"] if isinstance(table, dict) else table
        return f"{rows[0][1]:g}% to {rows[-1][1]:g}%"
    if place.get("on") == "state_tax":
        return f"{place['rate']:g}% of the state tax"
    return f"{place['rate']:g}%" if place["rate"] else "no local income tax"


def tax_labels(state: str, place_id: str, place: dict) -> tuple[str, str]:
    """What to call the state and the local tax."""
    if place_id in (NO_PLACE, CUSTOM_PLACE):
        local = "Local income tax"
    else:
        local = f"{place['name'].split(' (')[0]} local tax"
    return f"{STATES[state]['name']} income tax", local


def notes(state: str, place: dict) -> list[str]:
    """Where the figures are older than the tax year."""
    result = []
    if older := STATES[state].get("older"):
        result.append(
            f"{STATES[state]['name']} hasn't published every {TAX_YEAR} amount, "
            f"so this uses the latest ones for: {older}."
        )
    if place["year"] < TAX_YEAR:
        result.append(
            f"The {place['name']} rate is from the latest list found, not one for {TAX_YEAR}."
        )
    return result

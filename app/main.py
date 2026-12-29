from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import APP_NAME, BASE_DIR
from app.errors import InvalidInputError, NotFoundError
from app.routers import (
    bills,
    budget,
    charges,
    comparisons,
    csv_files,
    incomes,
    locations,
    pages,
    savings,
    settings,
)

# Tables are created by Alembic, not here. Run `uv run alembic upgrade head` first.
app = FastAPI(title=APP_NAME)


@app.exception_handler(NotFoundError)
def handle_not_found(_request: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(InvalidInputError)
def handle_invalid_input(_request: Request, exc: InvalidInputError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


for feature in (
    budget,
    incomes,
    bills,
    charges,
    savings,
    settings,
    locations,
    comparisons,
    csv_files,
    pages,
):
    app.include_router(feature.router)

app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")

import time

from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

from app.config import APP_NAME, BASE_DIR
from app.settings import MAX_AVERAGE_MONTHS, MAX_EXEMPTIONS
from app.taxes import FILING_STATUSES, TAX_YEAR

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=BASE_DIR / "app" / "templates")

# Add a page here and it appears in the nav: (key, URL, label)
NAV = [
    ("summary", "/", "Summary"),
    ("incomes", "/incomes", "Income"),
    ("bills", "/bills", "Bills & deductions"),
    ("charges", "/charges", "Moving bills"),
    ("savings", "/savings", "Savings"),
    ("compare", "/compare", "Compare cities"),
    ("settings", "/settings", "Settings"),
]

templates.env.globals.update(
    app_name=APP_NAME,
    nav=NAV,
    tax_year=TAX_YEAR,
    # Changes on every restart, so browsers fetch new CSS/JS after an update.
    static_version=int(time.time()),
)


@router.get("/")
def summary_page(request: Request):
    return templates.TemplateResponse(request, "summary.html", {"active_page": "summary"})


@router.get("/incomes")
def incomes_page(request: Request):
    return templates.TemplateResponse(request, "incomes.html", {"active_page": "incomes"})


@router.get("/bills")
def bills_page(request: Request):
    return templates.TemplateResponse(request, "bills.html", {"active_page": "bills"})


@router.get("/charges")
def charges_page(request: Request):
    return templates.TemplateResponse(
        request, "charges.html", {"active_page": "charges", "max_months": MAX_AVERAGE_MONTHS}
    )


@router.get("/savings")
def savings_page(request: Request):
    return templates.TemplateResponse(request, "savings.html", {"active_page": "savings"})


@router.get("/compare")
def compare_page(request: Request):
    return templates.TemplateResponse(request, "compare.html", {"active_page": "compare"})


@router.get("/settings")
def settings_page(request: Request):
    return templates.TemplateResponse(
        request,
        "settings.html",
        {
            "active_page": "settings",
            "filing_statuses": FILING_STATUSES,
            "max_exemptions": MAX_EXEMPTIONS,
        },
    )

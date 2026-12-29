import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

TaxType = Literal["pre-tax", "post-tax"]
Mode = Literal["fixed", "percent"]
Basis = Literal["pre-tax", "post-tax", "taxable", "after_federal_fica", "income"]

# --- Requests. Each "Write" is used for both creating and updating. ---


class IncomeWrite(BaseModel):
    name: str
    tax_type: TaxType
    frequency: Literal["monthly", "salary"]
    amount: float


class EntryWrite(BaseModel):
    """What bills and savings have in common."""

    name: str
    tax_type: TaxType
    mode: Mode
    value: float
    basis: Basis | None = None
    basis_income_id: int | None = None


class BillWrite(EntryWrite):
    kind: Literal["bill", "deduction"]


class SavingWrite(EntryWrite):
    period: Literal["monthly", "per_paycheck"]


class ChargeWrite(BaseModel):
    category: str
    amount: float
    date: datetime.date


class SettingsWrite(BaseModel):
    """Only the settings that are sent are changed."""

    filing_status: str | None = None
    ohio_exemptions: int | None = None
    avg_window: int | None = None
    state: str | None = None
    place: str | None = None
    local_rate: float | None = None


class CsvSave(BaseModel):
    name: str
    overwrite: bool = False


class CsvLoad(BaseModel):
    name: str


class ComparisonCost(BaseModel):
    kind: Literal["bill", "saving", "moving", "new"]
    name: str
    amount: float


class ComparisonWrite(BaseModel):
    state: str
    place: str
    salary: float
    city: str | None = None
    local_rate: float = 0.0
    costs: list[ComparisonCost] = []


# --- Responses ---


class IncomeOut(IncomeWrite):
    id: int
    monthly_amount: float
    used_by: list[str]


class BillOut(BillWrite):
    id: int
    details: str
    monthly_amount: float


class SavingOut(SavingWrite):
    id: int
    details: str
    monthly_amount: float


class ChargeOut(ChargeWrite):
    model_config = ConfigDict(from_attributes=True)

    id: int


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    filing_status: str
    ohio_exemptions: int
    avg_window: int
    state: str
    place: str
    local_rate: float


class StateOut(BaseModel):
    code: str
    name: str


class PlaceOut(BaseModel):
    id: str
    name: str
    rate: str


class CsvFileOut(BaseModel):
    name: str
    modified: datetime.datetime


class ImportOut(BaseModel):
    imported: int
    skipped_lines: list[int]


class ComparisonResult(BaseModel):
    """The salary is for a year and the paycheck for two weeks. The rest is monthly."""

    title: str
    salary: float
    paycheck: float
    gross: float
    federal_tax: float
    fica: float
    state_tax: float
    local_tax: float
    deductions: float
    bills: float
    savings: float
    left_over: float


class ComparisonOut(ComparisonResult):
    id: int
    state: str
    place: str
    city: str | None
    local_rate: float
    costs: list[ComparisonCost]
    unused: list[str]
    notes: list[str]
    salary_to_match: float | None


class CurrentCost(ComparisonCost):
    unit: str
    details: str


class ComparisonsOut(BaseModel):
    job: str | None
    current_costs: list[CurrentCost]
    today: ComparisonResult
    comparisons: list[ComparisonOut]

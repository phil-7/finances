from datetime import date

from sqlalchemy import Column, Date, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.database import Base
from app.locations import DEFAULT_PLACE, DEFAULT_STATE


class Income(Base):
    __tablename__ = "incomes"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    tax_type = Column(String, nullable=False)  # pre-tax (gross pay) / post-tax (not taxed again)
    frequency = Column(String, nullable=False)  # monthly / salary
    amount = Column(Float, nullable=False)  # as entered: a year's pay for a salary, else a month's
    date = Column(Date, default=date.today, nullable=False)


class Bill(Base):
    """A monthly bill, or a deduction taken from every paycheck."""

    __tablename__ = "bills"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    kind = Column(String, nullable=False)  # bill (monthly) / deduction (per paycheck)
    tax_type = Column(String, nullable=False)  # pre-tax lowers taxable wages
    mode = Column(String, nullable=False)  # fixed / percent
    value = Column(Float, nullable=False)  # dollars or percent, depending on mode
    basis = Column(String, nullable=True)  # what a percentage is of
    # Set when basis is "income". Becomes NULL if that income is deleted.
    basis_income_id = Column(Integer, ForeignKey("incomes.id", ondelete="SET NULL"), nullable=True)
    date = Column(Date, default=date.today, nullable=False)


class Saving(Base):
    __tablename__ = "savings"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    period = Column(String, nullable=False)  # monthly / per_paycheck
    tax_type = Column(String, nullable=False)
    mode = Column(String, nullable=False)
    value = Column(Float, nullable=False)
    basis = Column(String, nullable=True)
    basis_income_id = Column(Integer, ForeignKey("incomes.id", ondelete="SET NULL"), nullable=True)
    date = Column(Date, default=date.today, nullable=False)


class Charge(Base):
    """One charge for a bill that varies, such as groceries. Budgeted as a monthly average."""

    __tablename__ = "charges"

    id = Column(Integer, primary_key=True)
    category = Column(String, nullable=False, index=True)
    amount = Column(Float, nullable=False)
    date = Column(Date, nullable=False)


class Settings(Base):
    """Always exactly one row, with id 1."""

    __tablename__ = "settings"

    id = Column(Integer, primary_key=True)
    filing_status = Column(String, default="Single", nullable=False)
    # Everyone on the tax return, for every state. Named for Ohio in the CSV format too.
    ohio_exemptions = Column(Integer, default=1, nullable=False)
    avg_window = Column(Integer, default=6, nullable=False)
    state = Column(String, default=DEFAULT_STATE, nullable=False)  # two-letter code
    place = Column(String, default=DEFAULT_PLACE, nullable=False)  # id in places.json/none/custom
    local_rate = Column(Float, default=0.0, nullable=False)  # percent, used when place is custom


class Comparison(Base):
    """Another city and salary to compare the budget with."""

    __tablename__ = "comparisons"

    id = Column(Integer, primary_key=True)
    state = Column(String, nullable=False)
    place = Column(String, nullable=False)  # as in Settings
    city = Column(String, nullable=True)  # typed in, for a place that isn't in places.json
    local_rate = Column(Float, default=0.0, nullable=False)
    salary = Column(Float, nullable=False)  # a year's pay

    costs = relationship(
        "ComparisonCost", cascade="all, delete-orphan", order_by="ComparisonCost.id"
    )


class ComparisonCost(Base):
    """A cost that would be different there. Anything not listed stays as it is in the budget."""

    __tablename__ = "comparison_costs"

    id = Column(Integer, primary_key=True)
    comparison_id = Column(
        Integer, ForeignKey("comparisons.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind = Column(String, nullable=False)  # bill / saving / moving (a category) / new
    name = Column(String, nullable=False)  # of the entry it replaces, or of the new monthly bill
    amount = Column(Float, nullable=False)  # as often as the entry it replaces; 0 removes it

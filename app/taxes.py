"""Tax tables and formulas. To move to a new tax year, update the numbers in this file."""

TAX_YEAR = 2026

# Federal ordinary income rates: (upper limit of the bracket, rate).
FEDERAL_BRACKETS = {
    "Single": (
        (12400, 0.10), (50400, 0.12), (105700, 0.22), (201775, 0.24),
        (256225, 0.32), (640600, 0.35), (None, 0.37),
    ),
    "Married filing jointly": (
        (24800, 0.10), (100800, 0.12), (211400, 0.22), (403550, 0.24),
        (512450, 0.32), (768700, 0.35), (None, 0.37),
    ),
    "Married filing separately": (
        (12400, 0.10), (50400, 0.12), (105700, 0.22), (201775, 0.24),
        (256225, 0.32), (384350, 0.35), (None, 0.37),
    ),
    "Head of household": (
        (17700, 0.10), (67450, 0.12), (105700, 0.22), (201750, 0.24),
        (256200, 0.32), (640600, 0.35), (None, 0.37),
    ),
}  # fmt: skip
FILING_STATUSES = tuple(FEDERAL_BRACKETS)
STANDARD_DEDUCTIONS = {
    "Single": 16100,
    "Married filing jointly": 32200,
    "Married filing separately": 16100,
    "Head of household": 24150,
}

# Ohio individual income tax (Ohio Revised Code 5747.02 and 5747.025).
OHIO_TAXABLE_THRESHOLD = 26050
OHIO_TAX_AT_THRESHOLD = 332.00
OHIO_MARGINAL_RATE = 0.0275
OHIO_EXEMPTION_AMOUNTS = ((40000, 2350), (80000, 2100), (None, 1850))

# Centerville's municipal rate. Ignores any credit for tax paid to another city.
CENTERVILLE_TAX_RATE = 0.0225

# Employee share of FICA.
SOCIAL_SECURITY_RATE = 0.062
SOCIAL_SECURITY_WAGE_BASE = 184500
MEDICARE_RATE = 0.0145
ADDITIONAL_MEDICARE_RATE = 0.009
ADDITIONAL_MEDICARE_THRESHOLD = 200000


def federal_tax(wages: float, filing_status: str) -> float:
    """Annual income tax after the standard deduction, before credits."""
    taxable = max(wages - STANDARD_DEDUCTIONS[filing_status], 0.0)
    tax = lower = 0.0
    for upper, rate in FEDERAL_BRACKETS[filing_status]:
        if upper is None or taxable <= upper:
            return tax + (taxable - lower) * rate
        tax += (upper - lower) * rate
        lower = upper
    return tax


def ohio_tax(wages: float, exemptions: int) -> float:
    exemption = next(
        amount for limit, amount in OHIO_EXEMPTION_AMOUNTS if limit is None or wages <= limit
    )
    taxable = max(wages - exemptions * exemption, 0.0)
    if taxable <= OHIO_TAXABLE_THRESHOLD:
        return 0.0
    return OHIO_TAX_AT_THRESHOLD + (taxable - OHIO_TAXABLE_THRESHOLD) * OHIO_MARGINAL_RATE


def social_security_tax(fica_wages: float) -> float:
    return min(fica_wages, SOCIAL_SECURITY_WAGE_BASE) * SOCIAL_SECURITY_RATE


def medicare_tax(fica_wages: float) -> float:
    extra = max(fica_wages - ADDITIONAL_MEDICARE_THRESHOLD, 0.0) * ADDITIONAL_MEDICARE_RATE
    return fica_wages * MEDICARE_RATE + extra


def centerville_tax(gross_wages: float) -> float:
    return gross_wages * CENTERVILLE_TAX_RATE

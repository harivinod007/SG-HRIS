"""Singapore statutory configuration — the SINGLE source of truth for every rate.

.. warning::
   ``REVIEW_BEFORE_PRODUCTION`` is ``True``. The values below are structurally correct,
   effective-dated demonstration configuration modelled on CPF Board / IRAS / GIRO
   publications. They have **not** been certified against the authorities' current
   published tables. Every value must be verified against CPF Board, IRAS and the
   receiving bank's file specification before a single real payroll run. This flag is
   surfaced in the README and prominently on the Statutory Settings page — the system
   never presents these figures as verified compliance.

Frozen rule (docs/CONTRACT.md §5): no other module may contain a statutory numeric
literal. ``cpf.py``, ``payroll_engine.py``, ``iras.py`` and ``giro.py`` read everything
from here.

Boundary conventions — both boundaries are **inclusive of the lower band**:

* Age bands: an employee aged exactly 55 falls in ``UP_TO_55``; exactly 60 in ``A55_60``;
  exactly 65 in ``A60_65``; exactly 70 in ``A65_70``. Read as "up to and including".
* Wage bands: total wages of exactly ``$50`` fall in the no-contribution band; exactly
  ``$500`` in the employer-only band; exactly ``$750`` in the graduated band.

Age is computed as completed years at the **last day of the contribution month**, matching
CPF's "age attained" convention.
"""

import enum
from datetime import date
from decimal import Decimal
from typing import NamedTuple

#: Hard gate. Never flip this to False without a documented statutory review.
REVIEW_BEFORE_PRODUCTION = True

SOURCE = (
    "Modelled on CPF Board contribution rates for private-sector employees and Singapore "
    "Permanent Residents (3rd year onwards), IRAS IR8A/IR21 return field sets, and a "
    "generic Singapore inter-bank GIRO fixed-width layout. Demonstration configuration — "
    "verify against the authorities before production use."
)


class AgeBand(str, enum.Enum):
    """CPF age bands. Boundaries are inclusive of the lower band (see module docstring)."""

    UP_TO_55 = "UP_TO_55"
    A55_60 = "A55_60"
    A60_65 = "A60_65"
    A65_70 = "A65_70"
    OVER_70 = "OVER_70"


class WageBand(str, enum.Enum):
    """CPF total-wage bands. Boundaries are inclusive of the lower band."""

    UP_TO_50 = "UP_TO_50"
    W50_500 = "W50_500"
    W500_750 = "W500_750"
    ABOVE_750 = "ABOVE_750"


class CpfRateRow(NamedTuple):
    """One effective-dated CPF contribution rate row.

    Attributes:
        effective_from: The first date on which this row applies.
        age_band: The employee's age band.
        wage_band: The total-wages band.
        employer_pct: Employer contribution as a fraction of total wages.
        employee_pct: Employee contribution as a fraction of total wages.
        graduated_employee_factor: For the ``W500_750`` band only, the multiplier applied
            to ``(total_wages - 500)`` to phase the employee share in. Zero elsewhere.
    """

    effective_from: date
    age_band: AgeBand
    wage_band: WageBand
    employer_pct: Decimal
    employee_pct: Decimal
    graduated_employee_factor: Decimal


def _bands_for(
    effective_from: date, age_band: AgeBand, employer: str, employee: str
) -> list[CpfRateRow]:
    """Expand one age band's headline rates across all four wage bands.

    The wage-band structure is uniform across age bands: no contribution at or below $50,
    employer-only up to $500, a graduated employee share to $750, then full rates. Encoding
    it once here keeps the table declarative and removes the risk of a transcription slip
    in 20 hand-written rows.

    Args:
        effective_from: Effective date for the generated rows.
        age_band: The age band these rates apply to.
        employer: Employer rate as a decimal string, e.g. ``"0.17"``.
        employee: Employee rate as a decimal string, e.g. ``"0.20"``.

    Returns:
        Four :class:`CpfRateRow` rows, one per wage band.
    """
    employer_pct = Decimal(employer)
    employee_pct = Decimal(employee)
    zero = Decimal("0")
    # CPF phases the employee share in over the $500-$750 band at three times the headline
    # employee rate applied to wages above $500.
    graduated_factor = employee_pct * Decimal("3")
    return [
        CpfRateRow(effective_from, age_band, WageBand.UP_TO_50, zero, zero, zero),
        CpfRateRow(
            effective_from, age_band, WageBand.W50_500, employer_pct, zero, zero
        ),
        CpfRateRow(
            effective_from,
            age_band,
            WageBand.W500_750,
            employer_pct,
            zero,
            graduated_factor,
        ),
        CpfRateRow(
            effective_from,
            age_band,
            WageBand.ABOVE_750,
            employer_pct,
            employee_pct,
            zero,
        ),
    ]


#: Effective-dated CPF contribution rates. Later effective dates supersede earlier ones.
CPF_RATE_TABLE: list[CpfRateRow] = [
    # --- Effective 1 January 2025 ---
    *_bands_for(date(2025, 1, 1), AgeBand.UP_TO_55, "0.17", "0.20"),
    *_bands_for(date(2025, 1, 1), AgeBand.A55_60, "0.155", "0.17"),
    *_bands_for(date(2025, 1, 1), AgeBand.A60_65, "0.12", "0.115"),
    *_bands_for(date(2025, 1, 1), AgeBand.A65_70, "0.09", "0.075"),
    *_bands_for(date(2025, 1, 1), AgeBand.OVER_70, "0.075", "0.05"),
    # --- Effective 1 January 2026 (senior-worker rates continue stepping up) ---
    *_bands_for(date(2026, 1, 1), AgeBand.UP_TO_55, "0.17", "0.20"),
    *_bands_for(date(2026, 1, 1), AgeBand.A55_60, "0.16", "0.175"),
    *_bands_for(date(2026, 1, 1), AgeBand.A60_65, "0.13", "0.125"),
    *_bands_for(date(2026, 1, 1), AgeBand.A65_70, "0.09", "0.075"),
    *_bands_for(date(2026, 1, 1), AgeBand.OVER_70, "0.075", "0.05"),
]


class CeilingRow(NamedTuple):
    """An effective-dated CPF wage ceiling.

    Attributes:
        effective_from: The first date on which this ceiling applies.
        amount: The ceiling amount in Singapore dollars.
    """

    effective_from: date
    amount: Decimal


#: Ordinary Wage ceiling — the maximum monthly ordinary wage attracting CPF.
OW_CEILING_TABLE: list[CeilingRow] = [
    CeilingRow(date(2025, 1, 1), Decimal("7400.00")),
    CeilingRow(date(2026, 1, 1), Decimal("8000.00")),
]

#: Total annual wage base used to derive the Additional Wage ceiling.
AW_ANNUAL_BASE_TABLE: list[CeilingRow] = [
    CeilingRow(date(2025, 1, 1), Decimal("102000.00")),
    CeilingRow(date(2026, 1, 1), Decimal("102000.00")),
]

#: Wage-band thresholds, in dollars. Inclusive of the lower band at each boundary.
WAGE_BAND_LOW = Decimal("50.00")
WAGE_BAND_MID = Decimal("500.00")
WAGE_BAND_HIGH = Decimal("750.00")

#: Age-band thresholds, in completed years. Inclusive of the lower band at each boundary.
AGE_BAND_THRESHOLDS: list[tuple[int, AgeBand]] = [
    (55, AgeBand.UP_TO_55),
    (60, AgeBand.A55_60),
    (65, AgeBand.A60_65),
    (70, AgeBand.A65_70),
]


def resolve_age_band(age: int) -> AgeBand:
    """Map a completed age in years to its CPF age band.

    Args:
        age: Completed years of age at the end of the contribution month.

    Returns:
        The matching :class:`AgeBand`. An age of exactly 55 resolves to ``UP_TO_55``,
        exactly 60 to ``A55_60``, and so on.

    Raises:
        ValueError: If ``age`` is negative.
    """
    if age < 0:
        raise ValueError(f"Age cannot be negative, got {age}")
    for threshold, band in AGE_BAND_THRESHOLDS:
        if age <= threshold:
            return band
    return AgeBand.OVER_70


def resolve_wage_band(total_wages: Decimal) -> WageBand:
    """Map total wages to the CPF wage band.

    Args:
        total_wages: Total wages for the month, in dollars.

    Returns:
        The matching :class:`WageBand`. Exactly ``$50`` resolves to ``UP_TO_50``, exactly
        ``$500`` to ``W50_500``, exactly ``$750`` to ``W500_750``.

    Raises:
        ValueError: If ``total_wages`` is negative.
    """
    if total_wages < 0:
        raise ValueError(f"Total wages cannot be negative, got {total_wages}")
    if total_wages <= WAGE_BAND_LOW:
        return WageBand.UP_TO_50
    if total_wages <= WAGE_BAND_MID:
        return WageBand.W50_500
    if total_wages <= WAGE_BAND_HIGH:
        return WageBand.W500_750
    return WageBand.ABOVE_750


def get_cpf_rates(age: int, total_wages: Decimal, on_date: date) -> CpfRateRow:
    """Look up the CPF rate row for an employee's age, wages and contribution date.

    Args:
        age: Completed years of age at the end of the contribution month.
        total_wages: Total wages for the month, in dollars.
        on_date: The contribution date.

    Returns:
        The effective :class:`CpfRateRow`.

    Raises:
        ValueError: If no effective row matches, naming the unmatched key so the caller can
            see exactly which band and date failed rather than guessing.
    """
    age_band = resolve_age_band(age)
    wage_band = resolve_wage_band(total_wages)
    candidates = [
        row
        for row in CPF_RATE_TABLE
        if row.age_band is age_band
        and row.wage_band is wage_band
        and row.effective_from <= on_date
    ]
    if not candidates:
        raise ValueError(
            f"No CPF rate configured for age_band={age_band.value}, "
            f"wage_band={wage_band.value}, on_date={on_date.isoformat()}"
        )
    return max(candidates, key=lambda row: row.effective_from)


def _latest_ceiling(table: list[CeilingRow], on_date: date, label: str) -> Decimal:
    """Return the newest ceiling effective on or before ``on_date``.

    Args:
        table: The ceiling table to search.
        on_date: The date to resolve against.
        label: Human-readable ceiling name, used in the error message.

    Returns:
        The effective ceiling amount.

    Raises:
        ValueError: If no row is effective on ``on_date``.
    """
    candidates = [row for row in table if row.effective_from <= on_date]
    if not candidates:
        raise ValueError(f"No {label} configured for {on_date.isoformat()}")
    return max(candidates, key=lambda row: row.effective_from).amount


def get_ow_ceiling(on_date: date) -> Decimal:
    """Return the Ordinary Wage ceiling effective on a date.

    Args:
        on_date: The contribution date.

    Returns:
        The monthly Ordinary Wage ceiling in dollars.

    Raises:
        ValueError: If no ceiling is configured for that date.
    """
    return _latest_ceiling(OW_CEILING_TABLE, on_date, "Ordinary Wage ceiling")


def get_aw_ceiling(on_date: date, ordinary_wages_ytd: Decimal) -> Decimal:
    """Return the remaining Additional Wage ceiling for the year.

    The AW ceiling is the annual base less the ordinary wages already subject to CPF in
    the calendar year. It never goes negative — a fully-consumed ceiling returns zero.

    Args:
        on_date: The contribution date.
        ordinary_wages_ytd: Ordinary wages already subject to CPF this calendar year.

    Returns:
        The remaining Additional Wage ceiling in dollars, floored at zero.

    Raises:
        ValueError: If no annual base is configured, or ``ordinary_wages_ytd`` is negative.
    """
    if ordinary_wages_ytd < 0:
        raise ValueError(
            f"Year-to-date ordinary wages cannot be negative, got {ordinary_wages_ytd}"
        )
    base = _latest_ceiling(AW_ANNUAL_BASE_TABLE, on_date, "Additional Wage annual base")
    remaining = base - ordinary_wages_ytd
    return remaining if remaining > 0 else Decimal("0.00")


class IrasField(NamedTuple):
    """One field in an IRAS return.

    Attributes:
        code: The IRAS field code.
        label: Human-readable field label.
        source_attr: The payslip/employee attribute the value is drawn from.
    """

    code: str
    label: str
    source_attr: str


#: IR8A — Return of Employee's Remuneration, filed annually for each employee.
IR8A_FIELDS: list[IrasField] = [
    IrasField("d1", "Gross salary, fees, leave pay, wages and overtime pay", "gross"),
    IrasField("d2", "Bonus (non-contractual)", "bonus"),
    IrasField("d3", "Director's fees", "director_fees"),
    IrasField("d4a", "Allowances — transport", "allowance_transport"),
    IrasField("d4b", "Allowances — meal", "allowance_meal"),
    IrasField("d4c", "Allowances — other", "allowance_other"),
    IrasField("d5", "Gross commission", "commission"),
    IrasField("d9", "Employee's compulsory CPF contribution", "cpf_employee"),
    IrasField("d10", "Employer's compulsory CPF contribution", "cpf_employer"),
    IrasField("d11", "Donations deducted through salary", "donations"),
    IrasField("d12", "Contributions to approved pension or provident fund", "pension"),
]

#: IR21 — Notification of a non-citizen employee's cessation of employment.
IR21_FIELDS: list[IrasField] = [
    IrasField("e1", "Date of cessation of employment", "cessation_date"),
    IrasField("e2", "Gross salary for the year of cessation", "gross"),
    IrasField("e3", "Bonus payable on cessation", "bonus"),
    IrasField("e4", "Allowances payable on cessation", "allowances"),
    IrasField("e5", "Gratuity, notice pay and ex-gratia payments", "gratuity"),
    IrasField("e6", "Unutilised leave encashed", "leave_encashment"),
    IrasField("e7", "Employee's compulsory CPF contribution", "cpf_employee"),
    IrasField("e8", "Employer's compulsory CPF contribution", "cpf_employer"),
    IrasField(
        "e9", "Amount of monies withheld pending tax clearance", "amount_withheld"
    ),
]


class GiroField(NamedTuple):
    """One fixed-width field in a GIRO bank file record.

    Attributes:
        name: Field identifier.
        offset: Zero-based start offset within the record.
        width: Field width in characters.
        justify: ``"L"`` for left-justified space-padded text, ``"R"`` for
            right-justified zero-padded numerics.
        source_attr: The attribute the value is drawn from, or None for a constant.
    """

    name: str
    offset: int
    width: int
    justify: str
    source_attr: str | None


#: Fixed record width for every GIRO record type.
GIRO_RECORD_WIDTH = 100

#: Record type indicators.
GIRO_HEADER_TYPE = "01"
GIRO_DETAIL_TYPE = "02"
GIRO_TRAILER_TYPE = "03"

#: Explicit field offsets so no module ever slices the record by magic index.
GIRO_RECORD_LAYOUT: dict[str, list[GiroField]] = {
    "header": [
        GiroField("record_type", 0, 2, "L", None),
        GiroField("originating_bank_code", 2, 4, "R", "bank_code"),
        GiroField("originating_branch_code", 6, 3, "R", "branch_code"),
        GiroField("originating_account_no", 9, 11, "R", "account_no"),
        GiroField("value_date", 20, 8, "L", "value_date"),
        GiroField("batch_reference", 28, 20, "L", "batch_reference"),
        GiroField("originator_name", 48, 40, "L", "originator_name"),
        GiroField("filler", 88, 12, "L", None),
    ],
    "detail": [
        GiroField("record_type", 0, 2, "L", None),
        GiroField("receiving_bank_code", 2, 4, "R", "bank_code"),
        GiroField("receiving_branch_code", 6, 3, "R", "branch_code"),
        GiroField("receiving_account_no", 9, 11, "R", "account_no"),
        GiroField("amount_cents", 20, 13, "R", "amount_cents"),
        GiroField("payee_reference", 33, 20, "L", "reference"),
        GiroField("payee_name", 53, 40, "L", "payee_name"),
        GiroField("filler", 93, 7, "L", None),
    ],
    "trailer": [
        GiroField("record_type", 0, 2, "L", None),
        GiroField("record_count", 2, 7, "R", "record_count"),
        GiroField("hash_total_cents", 9, 15, "R", "hash_total_cents"),
        GiroField("filler", 24, 76, "L", None),
    ],
}

#: Originating organisation details for the GIRO header record.
GIRO_ORIGINATOR = {
    "bank_code": "7171",
    "branch_code": "001",
    "account_no": "0123456789",
    "originator_name": "SINGAPORE RED CROSS SOCIETY",
}

#: Overtime multipliers by classification, per the Employment Act framework.
OVERTIME_MULTIPLIERS: dict[str, Decimal] = {
    "NORMAL": Decimal("1.5"),
    "REST_DAY": Decimal("2.0"),
    "PUBLIC_HOLIDAY": Decimal("2.0"),
}

#: Hours in a standard working month, used to derive an hourly rate from monthly salary.
STANDARD_MONTHLY_HOURS = Decimal("176")

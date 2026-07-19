"""CPF (Central Provident Fund) contribution computation.

Applies the effective-dated age band, wage band, Ordinary Wage (OW) monthly ceiling and
remaining Additional Wage (AW) annual ceiling, all read from
:mod:`app.services.statutory_config`. No statutory numeric literal appears in this module
(docs/CONTRACT.md §5) — the $500 phase-in threshold used for the graduated ``W500_750``
band is ``statutory_config.WAGE_BAND_MID``, and age/wage band boundaries resolve
deterministically per that module's inclusive-lower-band convention.
"""

from datetime import date
from decimal import Decimal
from typing import NamedTuple

from app.services import statutory_config
from app.services.money import ZERO, round_sgd


class CpfResult(NamedTuple):
    """The CPF contribution split for one employee for one contribution month.

    Attributes:
        employee: The employee's compulsory contribution, in dollars.
        employer: The employer's compulsory contribution, in dollars.
        total: The combined contribution, in dollars.
    """

    employee: Decimal
    employer: Decimal
    total: Decimal


def _completed_years(dob: date, on_date: date) -> int:
    """Return completed years of age on a date, matching CPF's "age attained" convention.

    Args:
        dob: The date of birth.
        on_date: The reference date.

    Returns:
        Completed years of age.
    """
    return (
        on_date.year - dob.year - ((on_date.month, on_date.day) < (dob.month, dob.day))
    )


def compute_cpf(
    ordinary_wages: Decimal,
    additional_wages: Decimal,
    dob: date,
    on_date: date,
    ordinary_wages_ytd: Decimal,
) -> CpfResult:
    """Compute an employee's CPF contribution for one contribution month.

    Ordinary Wages are capped at the monthly OW ceiling; Additional Wages are capped at
    whatever remains of the annual AW ceiling after the year-to-date Ordinary Wages. The
    combined, capped total is then banded by age and wage per
    :mod:`app.services.statutory_config`, and the $500-$750 band is phased in using
    ``row.graduated_employee_factor * (total_wages - statutory_config.WAGE_BAND_MID)``.

    Args:
        ordinary_wages: This month's Ordinary Wages, in dollars.
        additional_wages: This month's Additional Wages (e.g. overtime, bonus), in dollars.
        dob: The employee's date of birth.
        on_date: The last day of the contribution month — age is computed as completed
            years on this date.
        ordinary_wages_ytd: Ordinary Wages already subject to CPF this calendar year,
            excluding this month.

    Returns:
        The computed :class:`CpfResult`.

    Raises:
        ValueError: If ``ordinary_wages`` or ``additional_wages`` is negative, or no rate
            row is configured for the resolved age band, wage band and date.
    """
    if ordinary_wages < 0:
        raise ValueError(f"Ordinary wages cannot be negative, got {ordinary_wages}")
    if additional_wages < 0:
        raise ValueError(f"Additional wages cannot be negative, got {additional_wages}")

    ow_ceiling = statutory_config.get_ow_ceiling(on_date)
    capped_ow = min(ordinary_wages, ow_ceiling)

    aw_ceiling_remaining = statutory_config.get_aw_ceiling(on_date, ordinary_wages_ytd)
    capped_aw = min(additional_wages, aw_ceiling_remaining)

    total_wages = capped_ow + capped_aw
    age = _completed_years(dob, on_date)
    row = statutory_config.get_cpf_rates(age, total_wages, on_date)
    wage_band = statutory_config.resolve_wage_band(total_wages)

    if wage_band is statutory_config.WageBand.UP_TO_50:
        employee = ZERO
        employer = ZERO
    elif wage_band is statutory_config.WageBand.W50_500:
        employee = ZERO
        employer = round_sgd(total_wages * row.employer_pct)
    elif wage_band is statutory_config.WageBand.W500_750:
        employer = round_sgd(total_wages * row.employer_pct)
        employee = round_sgd(
            row.graduated_employee_factor
            * (total_wages - statutory_config.WAGE_BAND_MID)
        )
    else:
        employer = round_sgd(total_wages * row.employer_pct)
        employee = round_sgd(total_wages * row.employee_pct)

    return CpfResult(
        employee=employee, employer=employer, total=round_sgd(employee + employer)
    )

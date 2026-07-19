"""CPF contribution computation tests.

Tests the service layer directly because the statutory arithmetic is easier to exercise
without running a full payroll run for every boundary case.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.services.cpf import compute_cpf

#: The OW ceiling for 2026 in dollars.
OW_CEILING_2026 = Decimal("8000.00")

#: The AW annual base for 2026 in dollars.
AW_BASE_2026 = Decimal("102000.00")


def _completed_years(dob: date, on_date: date) -> int:
    """Mirror the service's age convention for test parameterisation."""
    return (
        on_date.year - dob.year - ((on_date.month, on_date.day) < (dob.month, dob.day))
    )


@pytest.mark.parametrize(
    ("age", "wages", "expected_employee", "expected_employer"),
    [
        # Wage-band boundaries at age 30 (UP_TO_55)
        (30, Decimal("50.00"), Decimal("0.00"), Decimal("0.00")),  # UP_TO_50
        (30, Decimal("50.01"), Decimal("0.00"), Decimal("8.50")),  # W50_500
        (30, Decimal("500.00"), Decimal("0.00"), Decimal("85.00")),
        (30, Decimal("500.01"), Decimal("0.01"), Decimal("85.00")),  # W500_750
        (30, Decimal("750.00"), Decimal("150.00"), Decimal("127.50")),
        (30, Decimal("750.01"), Decimal("150.00"), Decimal("127.50")),  # ABOVE_750
        # Age-band boundaries for 2026 rates (inclusive of lower band)
        (54, Decimal("3000.00"), Decimal("600.00"), Decimal("510.00")),  # UP_TO_55
        (55, Decimal("3000.00"), Decimal("600.00"), Decimal("510.00")),  # UP_TO_55
        (59, Decimal("3000.00"), Decimal("525.00"), Decimal("480.00")),  # A55_60
        (60, Decimal("3000.00"), Decimal("525.00"), Decimal("480.00")),  # A55_60
        (64, Decimal("3000.00"), Decimal("375.00"), Decimal("390.00")),  # A60_65
        (65, Decimal("3000.00"), Decimal("375.00"), Decimal("390.00")),  # A60_65
        (69, Decimal("3000.00"), Decimal("225.00"), Decimal("270.00")),  # A65_70
        (70, Decimal("3000.00"), Decimal("225.00"), Decimal("270.00")),  # A65_70
        (71, Decimal("3000.00"), Decimal("150.00"), Decimal("225.00")),  # OVER_70
    ],
)
def test_cpf_age_and_wage_band_boundaries(
    age: int,
    wages: Decimal,
    expected_employee: Decimal,
    expected_employer: Decimal,
) -> None:
    """CPF bands resolve correctly at every boundary."""
    on_date = date(2026, 6, 30)
    dob = date(on_date.year - age, 1, 1)
    result = compute_cpf(
        ordinary_wages=wages,
        additional_wages=Decimal("0"),
        dob=dob,
        on_date=on_date,
        ordinary_wages_ytd=Decimal("0"),
    )
    assert result.employee == expected_employee
    assert result.employer == expected_employer


def test_ow_ceiling_capping() -> None:
    """Ordinary wages above the monthly ceiling are capped."""
    on_date = date(2026, 6, 30)
    dob = date(1980, 1, 1)
    result = compute_cpf(
        ordinary_wages=Decimal("10000.00"),
        additional_wages=Decimal("0"),
        dob=dob,
        on_date=on_date,
        ordinary_wages_ytd=Decimal("0"),
    )
    # capped OW = 8000, employee 20% = 1600, employer 17% = 1360
    assert result.employee == Decimal("1600.00")
    assert result.employer == Decimal("1360.00")


def test_aw_annual_cap() -> None:
    """Additional wages are capped by the remaining AW ceiling after YTD OW."""
    on_date = date(2026, 6, 30)
    dob = date(1980, 1, 1)
    ytd_ow = Decimal("96000.00")  # 8000 * 12
    result = compute_cpf(
        ordinary_wages=Decimal("8000.00"),
        additional_wages=Decimal("10000.00"),
        dob=dob,
        on_date=on_date,
        ordinary_wages_ytd=ytd_ow,
    )
    # remaining AW ceiling = 102000 - 96000 = 6000
    # total wages = 8000 + 6000 = 14000
    assert result.employee == Decimal("2800.00")
    assert result.employer == Decimal("2380.00")


def test_cpf_exact_cent_assertions() -> None:
    """Monetary results are exact to the cent using Decimal."""
    on_date = date(2026, 6, 30)
    dob = date(1980, 1, 1)
    result = compute_cpf(
        ordinary_wages=Decimal("1234.56"),
        additional_wages=Decimal("0"),
        dob=dob,
        on_date=on_date,
        ordinary_wages_ytd=Decimal("0"),
    )
    assert result.total == result.employee + result.employer
    assert result.total == round(result.total, 2)
    assert isinstance(result.total, Decimal)


def test_cpf_negative_wages_rejected() -> None:
    """Negative wages raise ValueError."""
    on_date = date(2026, 6, 30)
    with pytest.raises(ValueError):
        compute_cpf(
            ordinary_wages=Decimal("-1.00"),
            additional_wages=Decimal("0"),
            dob=date(1980, 1, 1),
            on_date=on_date,
            ordinary_wages_ytd=Decimal("0"),
        )

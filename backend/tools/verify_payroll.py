"""Developer check: prove the seeded payroll arithmetic is exact.

Asserts, against the real seeded data, that for every payslip
``net = gross - total_deductions`` to the cent and that gross reconciles to its components.
Also exercises the CPF band boundaries, which are the values most likely to be subtly wrong.

Run with ``python -m tools.verify_payroll`` from the ``backend`` directory.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.database import SessionLocal


def check_payslips() -> list[str]:
    """Verify net-pay arithmetic across every seeded payslip.

    Returns:
        A list of failure descriptions; empty when every payslip reconciles.
    """
    from app.models.payroll import Payslip

    failures: list[str] = []
    db = SessionLocal()
    try:
        payslips = db.scalars(select(Payslip)).all()
        print(f"PAYSLIPS_CHECKED={len(payslips)}")
        for slip in payslips:
            gross = Decimal(slip.gross)
            deductions = Decimal(slip.total_deductions)
            net = Decimal(slip.net_pay)
            if net != gross - deductions:
                failures.append(
                    f"payslip {slip.id}: net {net} != gross {gross} - deductions {deductions}"
                )

            components = (
                Decimal(slip.basic_salary)
                + Decimal(slip.allowances)
                + Decimal(slip.overtime_pay)
            )
            if gross != components:
                failures.append(
                    f"payslip {slip.id}: gross {gross} != basic+allowances+overtime {components}"
                )
    finally:
        db.close()
    return failures


def check_cpf_boundaries() -> list[str]:
    """Exercise the CPF age and wage band boundaries.

    Boundary values are where a plausible-looking rate table is most likely to be wrong, so
    they are asserted explicitly rather than assumed.

    Returns:
        A list of failure descriptions; empty when every boundary resolves sensibly.
    """
    from app.services.statutory_config import (
        get_cpf_rates,
        resolve_age_band,
        resolve_wage_band,
    )

    failures: list[str] = []
    on_date = date(2026, 6, 1)

    expected_age = {
        54: "UP_TO_55",
        55: "UP_TO_55",
        56: "A55_60",
        60: "A55_60",
        61: "A60_65",
        65: "A60_65",
        66: "A65_70",
        70: "A65_70",
        71: "OVER_70",
    }
    for age, band in expected_age.items():
        actual = resolve_age_band(age).value
        if actual != band:
            failures.append(f"age {age} resolved to {actual}, expected {band}")

    expected_wage = {
        "50.00": "UP_TO_50",
        "50.01": "W50_500",
        "500.00": "W50_500",
        "500.01": "W500_750",
        "750.00": "W500_750",
        "750.01": "ABOVE_750",
    }
    for wage, band in expected_wage.items():
        actual = resolve_wage_band(Decimal(wage)).value
        if actual != band:
            failures.append(f"wage {wage} resolved to {actual}, expected {band}")

    # Rates must genuinely differ across age bands for the same wage, otherwise the age
    # banding is decorative.
    wage = Decimal("4000.00")
    rates = {age: get_cpf_rates(age, wage, on_date) for age in (30, 58, 62, 68, 75)}
    employee_rates = {row.employee_pct for row in rates.values()}
    if len(employee_rates) < 4:
        failures.append(f"employee rates barely vary across age bands: {employee_rates}")
    if rates[30].employee_pct <= rates[75].employee_pct:
        failures.append("a 30-year-old should contribute more than a 75-year-old")

    # The no-contribution band must genuinely produce zero.
    low = get_cpf_rates(30, Decimal("40.00"), on_date)
    if low.employer_pct != 0 or low.employee_pct != 0:
        failures.append(f"wages of $40 should attract no CPF, got {low}")

    print(f"CPF_BOUNDARY_CASES={len(expected_age) + len(expected_wage) + 3}")
    return failures


def check_giro() -> list[str]:
    """Verify that a generated GIRO file's trailer reconciles to its detail records.

    Returns:
        A list of failure descriptions; empty when the file reconciles or no approved run
        is available to test.
    """
    from app.models.payroll import PayrollRun, PayrollRunStatus

    failures: list[str] = []
    db = SessionLocal()
    try:
        run = db.scalar(
            select(PayrollRun).where(PayrollRun.status == PayrollRunStatus.APPROVED.value)
        )
        if run is None:
            print("GIRO_CHECK=skipped (no approved run)")
            return failures

        from app.services.giro import generate_giro_file

        result = generate_giro_file(db, run)
        path = getattr(result, "file_path", None) or str(result)
        content = open(path, encoding="utf-8").read().splitlines()

        details = [line for line in content if line.startswith("02")]
        trailers = [line for line in content if line.startswith("03")]
        if not trailers:
            failures.append("GIRO file has no trailer record")
            return failures

        total = sum(int(line[20:33]) for line in details)
        trailer_total = int(trailers[0][9:24])
        trailer_count = int(trailers[0][2:9])

        if trailer_total != total:
            failures.append(f"GIRO trailer hash total {trailer_total} != detail sum {total}")
        if trailer_count != len(details):
            failures.append(
                f"GIRO trailer count {trailer_count} != detail records {len(details)}"
            )
        widths = {len(line) for line in content}
        if widths != {100}:
            failures.append(f"GIRO records are not all 100 characters: {sorted(widths)}")

        print(f"GIRO_DETAIL_RECORDS={len(details)}")
        print(f"GIRO_HASH_TOTAL_CENTS={total}")
    except Exception as exc:  # pragma: no cover - reported, not raised
        failures.append(f"GIRO generation raised: {exc}")
    finally:
        db.close()
    return failures


def main() -> int:
    """Run every payroll check and report the outcome.

    Returns:
        Process exit code: 0 when all checks pass, 1 otherwise.
    """
    failures = check_payslips() + check_cpf_boundaries() + check_giro()
    if failures:
        print(f"\nFAILURES={len(failures)}")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("\nALL PAYROLL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

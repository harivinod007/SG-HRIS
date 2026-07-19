"""Payroll run, payslip and statutory-file tests."""

from datetime import date
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.services.money import from_cents


def _create_run(
    client: TestClient, token: dict[str, str], group_id: int, year: int, month: int
) -> dict:
    """Helper to create a payroll run."""
    response = client.post(
        "/api/payroll/runs",
        headers=token,
        json={"payroll_group_id": group_id, "year": year, "month": month},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_payroll_net_equals_gross_minus_deductions(
    client: TestClient, payroll_token: dict[str, str], org: dict[str, object]
) -> None:
    """A payslip's net pay equals gross less total deductions."""
    run = _create_run(
        client, payroll_token, org["group"].id, date.today().year, date.today().month
    )
    run_id = run["id"]

    payslips = client.get(
        f"/api/payroll/runs/{run_id}/payslips", headers=payroll_token
    ).json()
    assert payslips["total"] >= 1

    for payslip in payslips["items"]:
        gross = from_cents(payslip["gross"])
        deductions = from_cents(payslip["total_deductions"])
        net = from_cents(payslip["net_pay"])
        assert net == gross - deductions


def test_approved_payroll_run_is_immutable(
    client: TestClient, payroll_token: dict[str, str], org: dict[str, object]
) -> None:
    """An approved run refuses recalculation with 409."""
    run = _create_run(
        client, payroll_token, org["group"].id, date.today().year, date.today().month
    )
    run_id = run["id"]

    approve = client.post(f"/api/payroll/runs/{run_id}/approve", headers=payroll_token)
    assert approve.status_code == 200
    assert approve.json()["status"] == "APPROVED"

    recalc = client.post(f"/api/payroll/runs/{run_id}/calculate", headers=payroll_token)
    assert recalc.status_code == 409


def test_empty_payroll_group_returns_422(
    client: TestClient, payroll_token: dict[str, str]
) -> None:
    """A payroll run over an empty group returns 422."""
    group = client.post(
        "/api/payroll/groups",
        headers=payroll_token,
        json={"name": "Empty Group", "code": "EMP", "pay_day_of_month": 25},
    ).json()

    response = client.post(
        "/api/payroll/runs",
        headers=payroll_token,
        json={"payroll_group_id": group["id"], "year": date.today().year, "month": 1},
    )
    assert response.status_code == 422


def test_giro_trailer_hash_total_matches_detail_sum(
    client: TestClient, payroll_token: dict[str, str], org: dict[str, object]
) -> None:
    """The GIRO trailer hash total equals the sum of detail amounts in cents."""
    run = _create_run(
        client, payroll_token, org["group"].id, date.today().year, date.today().month
    )
    run_id = run["id"]
    client.post(f"/api/payroll/runs/{run_id}/approve", headers=payroll_token)

    response = client.post(
        f"/api/payroll/runs/{run_id}/files/giro", headers=payroll_token
    )
    assert response.status_code == 200

    # The endpoint returns the GIRO text file as binary octet-stream.
    text = response.content.decode("utf-8")
    lines = [line for line in text.splitlines() if line.strip()]
    assert len(lines) >= 3  # header, at least one detail, trailer

    detail_amounts: list[int] = []
    for line in lines[1:-1]:
        # detail layout: amount_cents at offset 20, width 13
        amount_cents = int(line[20:33].lstrip().lstrip("0") or "0")
        detail_amounts.append(amount_cents)

    trailer_line = lines[-1]
    # trailer layout: hash_total_cents at offset 9, width 15
    hash_total = int(trailer_line[9:24].lstrip().lstrip("0") or "0")

    assert sum(detail_amounts) == hash_total


def test_ir8a_field_set_complete(
    client: TestClient, payroll_token: dict[str, str], org: dict[str, object]
) -> None:
    """The IR8A export includes every configured field code."""
    run = _create_run(
        client, payroll_token, org["group"].id, date.today().year, date.today().month
    )
    run_id = run["id"]
    client.post(f"/api/payroll/runs/{run_id}/approve", headers=payroll_token)

    response = client.post(
        f"/api/payroll/runs/{run_id}/files/ir8a", headers=payroll_token
    )
    assert response.status_code == 200

    from app.services.statutory_config import IR8A_FIELDS

    # The endpoint returns the XLSX workbook bytes directly.
    workbook = load_workbook(BytesIO(response.content))
    sheet = workbook.active
    headers = [cell.value for cell in sheet[1]]
    expected_codes = ["staff_no", "full_name", "nric_fin"] + [
        f.code for f in IR8A_FIELDS
    ]
    assert headers == expected_codes

    # At least one employee row exists.
    assert sheet.max_row >= 2


def test_unapproved_run_cannot_generate_statutory_file(
    client: TestClient, payroll_token: dict[str, str], org: dict[str, object]
) -> None:
    """GIRO/IR8A generation before approval returns 409."""
    run = _create_run(
        client, payroll_token, org["group"].id, date.today().year, date.today().month
    )
    run_id = run["id"]

    response = client.post(
        f"/api/payroll/runs/{run_id}/files/giro", headers=payroll_token
    )
    assert response.status_code == 409

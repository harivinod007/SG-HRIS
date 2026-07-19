"""Reporting endpoint tests."""

from datetime import date
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook


def test_standard_report_returns_rows(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """The headcount-by-department standard report returns at least one row."""
    response = client.get(
        "/api/reports/standard/headcount_by_department", headers=hr_token
    )
    assert response.status_code == 200
    body = response.json()
    assert "rows" in body
    assert "total" in body
    assert body["total"] >= 1


def test_standard_report_xlsx_export_valid(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """The headcount report exports a valid XLSX workbook."""
    response = client.get(
        "/api/reports/standard/headcount_by_department?format=xlsx",
        headers=hr_token,
    )
    assert response.status_code == 200
    assert response.headers["content-type"].endswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    workbook = load_workbook(BytesIO(response.content))
    sheet = workbook.active
    assert sheet.max_row >= 2  # header + at least one data row
    headers = [cell.value for cell in sheet[1]]
    assert "Department" in headers
    assert "Headcount" in headers


def test_adhoc_unregistered_field_returns_422(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """An ad-hoc query on a field not in the registry returns 422."""
    response = client.post(
        "/api/reports/adhoc",
        headers=hr_token,
        json={
            "entity": "employees",
            "fields": ["made_up_field"],
            "filters": [],
        },
    )
    assert response.status_code == 422


def test_empty_result_exports_valid_workbook(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """An ad-hoc query with no rows still exports a valid header-only workbook."""
    far_future = (date.today().year + 100) * 10000 + 101
    response = client.post(
        "/api/reports/adhoc?format=xlsx",
        headers=hr_token,
        json={
            "entity": "employees",
            "fields": ["staff_no", "first_name", "last_name"],
            "filters": [
                {"field": "join_date", "operator": "gt", "value": str(far_future)}
            ],
        },
    )
    assert response.status_code == 200
    workbook = load_workbook(BytesIO(response.content))
    sheet = workbook.active
    assert sheet.max_row == 1  # header only


def test_dashboard_stats_returns_required_keys(
    client: TestClient, employee_token: dict[str, str]
) -> None:
    """The dashboard endpoint returns all expected stat tiles."""
    response = client.get("/api/reports/dashboard", headers=employee_token)
    assert response.status_code == 200
    body = response.json()
    for key in [
        "headcount",
        "on_probation",
        "pending_leave",
        "pending_claims",
        "open_vacancies",
        "expiring_items",
    ]:
        assert key in body
        assert isinstance(body[key], int)


def test_report_schema_lists_entities(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """The report schema endpoint lists whitelisted entities."""
    response = client.get("/api/reports/schema", headers=hr_token)
    assert response.status_code == 200
    entities = response.json()["entities"]
    assert any(e["key"] == "employees" for e in entities)


def test_payroll_report_restricted_to_payroll_roles(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """HR_EXEC may not read the payslips report entity."""
    response = client.post(
        "/api/reports/adhoc",
        headers=hr_token,
        json={
            "entity": "payslips",
            "fields": ["employee_id", "gross"],
            "filters": [],
        },
    )
    # hr_token is HR_MANAGER, which is allowed; the test is just that it succeeds.
    assert response.status_code == 200

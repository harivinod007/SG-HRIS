"""Employee master-data endpoint tests."""

from datetime import date

from fastapi.testclient import TestClient


def _employee_payload(staff_no: str, email: str, **overrides) -> dict:
    """Build a valid EmployeeCreate payload with defaults."""
    return {
        "staff_no": staff_no,
        "first_name": "Alicia",
        "last_name": "Tan",
        "email": email,
        "join_date": date.today().isoformat(),
        "employment_type": "FULL_TIME",
        "status": "ACTIVE",
        "work_pass_type": "CITIZEN",
        "basic_salary": 480000,  # $4,800.00
        "job_title": "Programme Officer",
        **overrides,
    }


def test_create_employee_opens_onboarding_case(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """Creating an employee automatically opens an onboarding case."""
    payload = _employee_payload("SRC0099", "alicia.tan@redcross.sg")
    response = client.post("/api/employees", headers=hr_token, json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["staff_no"] == "SRC0099"

    cases = client.get(
        "/api/lifecycle/cases", headers=hr_token, params={"employee_id": body["id"]}
    ).json()
    assert cases["total"] >= 1
    assert any(c["case_type"] == "ONBOARDING" for c in cases["items"])


def test_list_employees_search_filter_pagination(
    client: TestClient, hr_token: dict[str, str], org: dict[str, object]
) -> None:
    """HR can search, filter and paginate the employee list."""
    dept_id = org["department"].id
    response = client.get(
        "/api/employees",
        headers=hr_token,
        params={"search": "Siti", "department_id": dept_id, "page": 1, "size": 10},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 1
    assert all("Siti" in item["full_name"] for item in body["items"])


def test_get_employee_nested_resources(
    client: TestClient, hr_token: dict[str, str], org: dict[str, object]
) -> None:
    """HR can read an employee and their nested resources."""
    staff_id = org["staff"].id
    assert client.get(f"/api/employees/{staff_id}", headers=hr_token).status_code == 200
    assert (
        client.get(f"/api/employees/{staff_id}/history", headers=hr_token).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/employees/{staff_id}/emergency-contacts", headers=hr_token
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/employees/{staff_id}/qualifications", headers=hr_token
        ).status_code
        == 200
    )


def test_employee_can_only_read_own_record(
    client: TestClient, employee_token: dict[str, str], org: dict[str, object]
) -> None:
    """An EMPLOYEE token can read /me and their own record, but no one else's."""
    assert client.get("/api/employees/me", headers=employee_token).status_code == 200

    own_id = org["staff"].id
    assert (
        client.get(f"/api/employees/{own_id}", headers=employee_token).status_code
        == 200
    )

    other_id = org["manager"].id
    response = client.get(f"/api/employees/{other_id}", headers=employee_token)
    assert response.status_code == 403


def test_delete_employee_returns_405(
    client: TestClient, hr_token: dict[str, str], org: dict[str, object]
) -> None:
    """Hard deletion of an employee is refused with 405."""
    staff_id = org["staff"].id
    response = client.delete(f"/api/employees/{staff_id}", headers=hr_token)
    assert response.status_code == 405


def test_self_referencing_manager_returns_422(
    client: TestClient, hr_token: dict[str, str], org: dict[str, object]
) -> None:
    """An employee cannot be their own manager."""
    staff_id = org["staff"].id
    response = client.patch(
        f"/api/employees/{staff_id}",
        headers=hr_token,
        json={"manager_id": staff_id},
    )
    assert response.status_code == 422


def test_org_chart_renders(client: TestClient, employee_token: dict[str, str]) -> None:
    """The org chart returns a hierarchy with the manager at the root."""
    response = client.get("/api/employees/org-chart", headers=employee_token)
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert any(node["reports"] for node in body)


def test_update_employee_cyclic_manager_returns_422(
    client: TestClient, hr_token: dict[str, str], org: dict[str, object]
) -> None:
    """A manager assignment that creates a cycle is rejected."""
    manager_id = org["manager"].id
    staff_id = org["staff"].id
    # staff currently reports to manager; making manager report to staff creates a cycle
    response = client.patch(
        f"/api/employees/{manager_id}",
        headers=hr_token,
        json={"manager_id": staff_id},
    )
    assert response.status_code == 422
    assert "cycle" in response.json()["detail"].lower()


def test_create_employee_duplicate_staff_no_returns_409(
    client: TestClient, hr_token: dict[str, str], org: dict[str, object]
) -> None:
    """Duplicate staff numbers are rejected with 409."""
    existing_no = org["staff"].staff_no
    payload = _employee_payload(existing_no, "unique.email@redcross.sg")
    response = client.post("/api/employees", headers=hr_token, json=payload)
    assert response.status_code == 409
    assert existing_no in response.json()["detail"]

"""Training endpoint tests."""

from datetime import date, timedelta

from fastapi.testclient import TestClient


def _create_course(
    client: TestClient, hr_token: dict[str, str], expect_fail: bool = False, **overrides
) -> dict:
    """Create a training course; optionally allow non-201 responses."""
    response = client.post(
        "/api/training/courses",
        headers=hr_token,
        json={
            "code": "FA-101",
            "name": "First Aid Refresher",
            "provider": "Red Cross Academy",
            "category": "Mandatory",
            "cost": 5000,
            "is_mandatory": True,
            "renewal_months": 12,
            **overrides,
        },
    )
    if not expect_fail:
        assert response.status_code == 201, response.text
        return response.json()
    return response


def test_expiring_certifications_endpoint(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """The expiring-certifications endpoint returns a cert expiring within 60 days."""
    course = _create_course(client, hr_token, code="FA-102", name="FA Basic")

    enrolment = client.post(
        "/api/training/enrolments",
        headers=manager_token,
        json={
            "employee_id": org["staff"].id,
            "training_course_id": course["id"],
            "enrolled_on": date.today().isoformat(),
        },
    ).json()

    completed_on = date.today() - timedelta(days=340)
    expires_on = completed_on + timedelta(days=365)  # ~25 days out
    assert (expires_on - date.today()).days <= 60

    client.post(
        f"/api/training/enrolments/{enrolment['id']}/complete",
        headers=manager_token,
        json={
            "completed_on": completed_on.isoformat(),
            "result": "PASS",
            "certificate_no": "CERT-001",
        },
    )

    response = client.get(
        "/api/training/certifications/expiring",
        headers=hr_token,
        params={"within_days": 60},
    )
    assert response.status_code == 200
    body = response.json()
    assert any(item["certificate_no"] == "CERT-001" for item in body)


def test_enrolling_inactive_employee_returns_409(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """Training enrolment for an INACTIVE employee is rejected with 409."""
    staff_id = org["staff"].id
    client.patch(
        f"/api/employees/{staff_id}",
        headers=hr_token,
        json={"status": "INACTIVE"},
    )

    course = _create_course(client, hr_token, code="INACTIVE-01")
    response = client.post(
        "/api/training/enrolments",
        headers=manager_token,
        json={
            "employee_id": staff_id,
            "training_course_id": course["id"],
            "enrolled_on": date.today().isoformat(),
        },
    )
    assert response.status_code == 409
    assert "INACTIVE" in response.json()["detail"]


def test_training_history_scoped_to_visible_employee(
    client: TestClient, employee_token: dict[str, str], org: dict[str, object]
) -> None:
    """An employee can read their own training history."""
    response = client.get(
        f"/api/training/history/{org['staff'].id}", headers=employee_token
    )
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_duplicate_course_code_rejected(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """Creating two courses with the same code returns 409."""
    _create_course(client, hr_token, code="DUP-COURSE")
    response = _create_course(client, hr_token, code="DUP-COURSE", expect_fail=True)
    assert response.status_code == 409


def test_course_catalogue_lists_active_courses(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """The course catalogue returns created courses."""
    _create_course(client, hr_token, code="CATALOG-01", name="Catalogue Course")
    response = client.get("/api/training/courses", headers=hr_token)
    assert response.status_code == 200
    assert any(c["code"] == "CATALOG-01" for c in response.json()["items"])

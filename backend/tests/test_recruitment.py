"""Recruitment endpoint tests."""

from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient


def _open_requisition(
    client: TestClient, manager_token: dict[str, str], dept_id: int
) -> dict:
    """Create and fully approve a manpower requisition."""
    req = client.post(
        "/api/recruitment/requisitions",
        headers=manager_token,
        json={
            "department_id": dept_id,
            "job_title": "Paramedic",
            "headcount": 1,
            "employment_type": "FULL_TIME",
            "justification": "Replacement",
            "budget_min": 300000,
            "budget_max": 500000,
        },
    )
    assert req.status_code == 201, req.text
    requisition = req.json()

    for _ in range(3):
        resp = client.post(
            f"/api/recruitment/requisitions/{requisition['id']}/approve",
            headers=manager_token,
        )
        assert resp.status_code == 200, resp.text
        requisition = resp.json()
    assert requisition["status"] == "OPEN"
    return requisition


def test_offer_accepted_creates_employee_and_onboarding_case(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """Accepting a sent offer creates an employee and opens onboarding."""
    requisition = _open_requisition(client, manager_token, org["department"].id)

    vacancy = client.post(
        "/api/recruitment/vacancies",
        headers=hr_token,
        json={
            "manpower_requisition_id": requisition["id"],
            "title": "Paramedic",
            "description": "Frontline role",
            "employment_type": "FULL_TIME",
        },
    ).json()

    candidate = client.post(
        "/api/recruitment/candidates",
        headers=hr_token,
        json={
            "first_name": "Catherine",
            "last_name": "Ho",
            "email": "catherine.ho@example.com",
            "phone": "+65 9123 4567",
        },
    ).json()

    application = client.post(
        "/api/recruitment/applications",
        headers=hr_token,
        json={
            "candidate_id": candidate["id"],
            "vacancy_id": vacancy["id"],
            "applied_on": date.today().isoformat(),
        },
    ).json()

    offer = client.post(
        "/api/recruitment/offers",
        headers=hr_token,
        json={
            "application_id": application["id"],
            "department_id": org["department"].id,
            "job_title": "Paramedic",
            "employment_type": "FULL_TIME",
            "offered_salary": 420000,
            "proposed_start_date": date.today().isoformat(),
        },
    ).json()

    sent = client.post(f"/api/recruitment/offers/{offer['id']}/send", headers=hr_token)
    assert sent.status_code == 200

    accept = client.post(
        f"/api/recruitment/offers/{offer['id']}/accept", headers=hr_token
    )
    assert accept.status_code == 200
    body = accept.json()
    assert body["employee_id"] is not None
    assert body["lifecycle_case_id"] is not None

    # Verify onboarding case exists.
    case = client.get(
        f"/api/lifecycle/cases/{body['lifecycle_case_id']}", headers=hr_token
    )
    assert case.status_code == 200
    assert case.json()["case_type"] == "ONBOARDING"


def test_unapproved_requisition_cannot_spawn_vacancy(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """Creating a vacancy against a non-OPEN requisition returns 409."""
    req = client.post(
        "/api/recruitment/requisitions",
        headers=manager_token,
        json={
            "department_id": org["department"].id,
            "job_title": "Nurse",
            "headcount": 1,
            "employment_type": "FULL_TIME",
            "justification": "Growth",
            "budget_min": 300000,
            "budget_max": 500000,
        },
    ).json()
    assert req["status"] == "RAISED"

    response = client.post(
        "/api/recruitment/vacancies",
        headers=hr_token,
        json={
            "manpower_requisition_id": req["id"],
            "title": "Nurse",
            "description": "Ward role",
            "employment_type": "FULL_TIME",
        },
    )
    assert response.status_code == 409


def test_duplicate_candidate_email_rejected(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """Registering a candidate with a duplicate email returns 409."""
    email = "duplicate@example.com"
    first = client.post(
        "/api/recruitment/candidates",
        headers=hr_token,
        json={"first_name": "One", "last_name": "Candidate", "email": email},
    )
    assert first.status_code == 201

    second = client.post(
        "/api/recruitment/candidates",
        headers=hr_token,
        json={"first_name": "Two", "last_name": "Candidate", "email": email},
    )
    assert second.status_code == 409
    assert "already exists" in second.json()["detail"].lower()


def test_requisition_rejection_chain(
    client: TestClient, manager_token: dict[str, str], org: dict[str, object]
) -> None:
    """A requisition can be rejected before it reaches OPEN."""
    req = client.post(
        "/api/recruitment/requisitions",
        headers=manager_token,
        json={
            "department_id": org["department"].id,
            "job_title": "Driver",
            "headcount": 1,
            "employment_type": "FULL_TIME",
            "justification": "Temporary need",
            "budget_min": 200000,
            "budget_max": 300000,
        },
    ).json()

    reject = client.post(
        f"/api/recruitment/requisitions/{req['id']}/reject",
        headers=manager_token,
        json={"reason": "Budget freeze"},
    )
    assert reject.status_code == 200
    assert reject.json()["status"] == "REJECTED"

    # Cannot approve a rejected requisition.
    approve = client.post(
        f"/api/recruitment/requisitions/{req['id']}/approve", headers=manager_token
    )
    assert approve.status_code == 409


def test_interview_in_the_past_rejected(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """Scheduling an interview in the past returns 422."""
    requisition = _open_requisition(client, manager_token, org["department"].id)
    vacancy = client.post(
        "/api/recruitment/vacancies",
        headers=hr_token,
        json={
            "manpower_requisition_id": requisition["id"],
            "title": "Role",
            "description": "Desc",
            "employment_type": "FULL_TIME",
        },
    ).json()
    candidate = client.post(
        "/api/recruitment/candidates",
        headers=hr_token,
        json={"first_name": "X", "last_name": "Y", "email": "xy@example.com"},
    ).json()
    application = client.post(
        "/api/recruitment/applications",
        headers=hr_token,
        json={
            "candidate_id": candidate["id"],
            "vacancy_id": vacancy["id"],
            "applied_on": date.today().isoformat(),
        },
    ).json()

    past = datetime.now(timezone.utc) - timedelta(hours=1)
    response = client.post(
        "/api/recruitment/interviews",
        headers=manager_token,
        json={"application_id": application["id"], "scheduled_at": past.isoformat()},
    )
    assert response.status_code == 422

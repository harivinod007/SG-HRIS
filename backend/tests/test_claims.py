"""Claims and benefits endpoint tests."""

from datetime import date

from fastapi.testclient import TestClient


def _create_claim_type(client: TestClient, token: dict[str, str]) -> dict:
    """Create a claim type with a generous annual cap."""
    response = client.post(
        "/api/claims/types",
        headers=token,
        json={
            "name": "Medical",
            "code": "MED",
            "annual_cap": 100000,  # $1,000.00
            "requires_receipt": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_submit_claim_approve_reject_flow(
    client: TestClient,
    employee_token: dict[str, str],
    manager_token: dict[str, str],
    hr_token: dict[str, str],
) -> None:
    """An employee submits a claim; their manager approves and then rejects is blocked."""
    claim_type = _create_claim_type(client, hr_token)
    response = client.post(
        "/api/claims",
        headers=employee_token,
        json={
            "claim_type_id": claim_type["id"],
            "claim_date": date.today().isoformat(),
            "amount": 5000,  # $50.00
            "description": "Dental check-up",
        },
    )
    assert response.status_code == 201
    claim_id = response.json()["id"]
    assert response.json()["status"] == "PENDING"

    approve = client.post(
        f"/api/claims/{claim_id}/approve", headers=manager_token, json={}
    )
    assert approve.status_code == 200
    assert approve.json()["status"] == "APPROVED"

    reject = client.post(
        f"/api/claims/{claim_id}/reject",
        headers=manager_token,
        json={"reason": "Oops"},
    )
    assert reject.status_code == 409


def test_self_approval_claim_forbidden(
    client: TestClient, employee_token: dict[str, str], hr_token: dict[str, str]
) -> None:
    """An employee cannot approve their own claim."""
    claim_type = _create_claim_type(client, hr_token)
    response = client.post(
        "/api/claims",
        headers=employee_token,
        json={
            "claim_type_id": claim_type["id"],
            "claim_date": date.today().isoformat(),
            "amount": 2000,
            "description": "Taxi fare",
        },
    )
    assert response.status_code == 201
    claim_id = response.json()["id"]

    self_approve = client.post(
        f"/api/claims/{claim_id}/approve", headers=employee_token, json={}
    )
    assert self_approve.status_code == 403


def test_negative_claim_amount_rejected(
    client: TestClient, employee_token: dict[str, str], hr_token: dict[str, str]
) -> None:
    """A non-positive claim amount is rejected with 422."""
    claim_type = _create_claim_type(client, hr_token)
    response = client.post(
        "/api/claims",
        headers=employee_token,
        json={
            "claim_type_id": claim_type["id"],
            "claim_date": date.today().isoformat(),
            "amount": 0,
            "description": "Invalid",
        },
    )
    assert response.status_code == 422


def test_duplicate_benefit_enrolment_rejected(
    client: TestClient, hr_token: dict[str, str], employee_token: dict[str, str]
) -> None:
    """Enrolling twice in the same active benefit plan returns 409."""
    plan = client.post(
        "/api/benefits/plans",
        headers=hr_token,
        json={
            "name": "Group Hospitalisation",
            "code": "GHS",
            "annual_value": 120000,
            "employee_contribution": 12000,
            "is_active": True,
        },
    ).json()

    first = client.post(
        "/api/benefits/enrol",
        headers=employee_token,
        json={"benefit_plan_id": plan["id"]},
    )
    assert first.status_code == 201

    second = client.post(
        "/api/benefits/enrol",
        headers=employee_token,
        json={"benefit_plan_id": plan["id"]},
    )
    assert second.status_code == 409
    assert "already actively enrolled" in second.json()["detail"].lower()


def test_claim_annual_cap_enforced(
    client: TestClient, hr_token: dict[str, str], employee_token: dict[str, str]
) -> None:
    """A claim that would exceed the annual cap is rejected with 409."""
    claim_type = client.post(
        "/api/claims/types",
        headers=hr_token,
        json={
            "name": "Optical",
            "code": "OPT",
            "annual_cap": 10000,  # $100.00
            "requires_receipt": True,
        },
    ).json()

    response = client.post(
        "/api/claims",
        headers=employee_token,
        json={
            "claim_type_id": claim_type["id"],
            "claim_date": date.today().isoformat(),
            "amount": 15000,  # $150.00
            "description": "New spectacles",
        },
    )
    assert response.status_code == 409
    assert "annual cap" in response.json()["detail"].lower()

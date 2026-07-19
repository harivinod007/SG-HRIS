"""Leave management endpoint tests."""

from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient


def _create_leave_type(client: TestClient, token: dict[str, str]) -> dict:
    """Create a generous annual-leave type."""
    response = client.post(
        "/api/leave/types",
        headers=token,
        json={
            "name": "Annual Leave",
            "code": "AL",
            "default_days_per_year": "14.0",
            "requires_attachment": False,
            "is_paid": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_leave_balance_decrements_on_approval(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """Approving a leave request reduces the employee's available balance."""
    leave_type = _create_leave_type(client, hr_token)
    staff_id = org["staff"].id
    year = date.today().year

    before = client.get(
        "/api/leave/balances",
        headers=manager_token,
        params={"employee_id": staff_id, "year": year},
    ).json()
    before_al = next(b for b in before if b["leave_type_id"] == leave_type["id"])
    before_available = Decimal(before_al["available_days"])

    start = date.today() + timedelta(days=14)
    end = start + timedelta(days=1)
    request = client.post(
        "/api/leave/requests",
        headers=hr_token,
        json={
            "employee_id": staff_id,
            "leave_type_id": leave_type["id"],
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "reason": "Family matters",
        },
    )
    assert request.status_code == 201
    request_id = request.json()["id"]
    days_requested = Decimal(request.json()["days_requested"])

    approve = client.post(
        f"/api/leave/requests/{request_id}/approve",
        headers=manager_token,
        json={"reason": "Approved"},
    )
    assert approve.status_code == 200

    after = client.get(
        "/api/leave/balances",
        headers=manager_token,
        params={"employee_id": staff_id, "year": year},
    ).json()
    after_al = next(b for b in after if b["leave_type_id"] == leave_type["id"])
    after_available = Decimal(after_al["available_days"])

    assert before_available - after_available == days_requested


def test_overlapping_leave_request_rejected(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """A leave request overlapping an active request is rejected with 409."""
    leave_type = _create_leave_type(client, hr_token)
    staff_id = org["staff"].id
    start = date.today() + timedelta(days=21)

    first = client.post(
        "/api/leave/requests",
        headers=hr_token,
        json={
            "employee_id": staff_id,
            "leave_type_id": leave_type["id"],
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=2)).isoformat(),
        },
    )
    assert first.status_code == 201

    second = client.post(
        "/api/leave/requests",
        headers=hr_token,
        json={
            "employee_id": staff_id,
            "leave_type_id": leave_type["id"],
            "start_date": (start + timedelta(days=1)).isoformat(),
            "end_date": (start + timedelta(days=3)).isoformat(),
        },
    )
    assert second.status_code == 409
    assert "overlap" in second.json()["detail"].lower()


def test_self_approval_forbidden(
    client: TestClient,
    employee_token: dict[str, str],
    hr_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """An employee cannot approve their own leave request."""
    # Employee creates a request for themselves.
    leave_type = _create_leave_type(client, hr_token)
    start = date.today() + timedelta(days=30)
    request = client.post(
        "/api/leave/requests",
        headers=employee_token,
        json={
            "leave_type_id": leave_type["id"],
            "start_date": start.isoformat(),
            "end_date": start.isoformat(),
            "reason": "Personal",
        },
    )
    assert request.status_code == 201
    request_id = request.json()["id"]

    response = client.post(
        f"/api/leave/requests/{request_id}/approve", headers=employee_token, json={}
    )
    assert response.status_code == 403


def test_reversed_dates_rejected(
    client: TestClient, employee_token: dict[str, str], hr_token: dict[str, str]
) -> None:
    """A leave request with end date before start date is rejected with 422."""
    leave_type = _create_leave_type(client, hr_token)
    start = date.today() + timedelta(days=10)
    end = start - timedelta(days=2)
    response = client.post(
        "/api/leave/requests",
        headers=employee_token,
        json={
            "leave_type_id": leave_type["id"],
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        },
    )
    assert response.status_code == 422


def test_leave_request_exceeds_balance(
    client: TestClient, employee_token: dict[str, str], hr_token: dict[str, str]
) -> None:
    """Requesting more days than available returns 409 naming the shortfall."""
    leave_type = _create_leave_type(client, hr_token)
    start = date.today() + timedelta(days=40)
    # Ask for far more days than the 14-day entitlement.
    response = client.post(
        "/api/leave/requests",
        headers=employee_token,
        json={
            "leave_type_id": leave_type["id"],
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=20)).isoformat(),
            "reason": "Long holiday",
        },
    )
    assert response.status_code == 409
    assert "short" in response.json()["detail"].lower()

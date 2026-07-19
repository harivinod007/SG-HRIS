"""Performance management endpoint tests."""

from datetime import date, timedelta

from fastapi.testclient import TestClient


def _open_cycle(client: TestClient, hr_token: dict[str, str]) -> dict:
    """Create an open performance cycle."""
    today = date.today()
    response = client.post(
        "/api/performance/cycles",
        headers=hr_token,
        json={
            "name": "Year End 2026",
            "cycle_type": "YEAR_END",
            "year": today.year,
            "opens_on": today.isoformat(),
            "closes_on": (today + timedelta(days=90)).isoformat(),
            "is_open": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _open_review(
    client: TestClient,
    manager_token: dict[str, str],
    cycle_id: int,
    employee_id: int,
) -> dict:
    """Open a review for an employee."""
    response = client.post(
        "/api/performance/reviews",
        headers=manager_token,
        json={"employee_id": employee_id, "performance_cycle_id": cycle_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_review_state_machine_happy_path(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    employee_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """A review advances DRAFT -> SELF_ASSESSED -> MANAGER_REVIEWED -> CALIBRATED -> FINALISED."""
    cycle = _open_cycle(client, hr_token)
    staff_id = org["staff"].id
    review = _open_review(client, manager_token, cycle["id"], staff_id)
    review_id = review["id"]
    assert review["state"] == "DRAFT"

    # Set a goal summing to 100 so the employee can self-assess.
    goal = client.post(
        "/api/performance/goals",
        headers=manager_token,
        json={
            "employee_id": staff_id,
            "performance_cycle_id": cycle["id"],
            "title": "Deliver programme outcomes",
            "weightage": "100.0",
        },
    )
    assert goal.status_code == 201

    # Employee submits self-assessment.
    sa = client.post(
        f"/api/performance/reviews/{review_id}/transition",
        headers=employee_token,
        json={"to_state": "SELF_ASSESSED"},
    )
    assert sa.status_code == 200
    assert sa.json()["state"] == "SELF_ASSESSED"

    # Manager reviews.
    mr = client.post(
        f"/api/performance/reviews/{review_id}/transition",
        headers=manager_token,
        json={"to_state": "MANAGER_REVIEWED"},
    )
    assert mr.status_code == 200
    assert mr.json()["state"] == "MANAGER_REVIEWED"

    # HR calibrates.
    cal = client.post(
        f"/api/performance/reviews/{review_id}/transition",
        headers=hr_token,
        json={"to_state": "CALIBRATED"},
    )
    assert cal.status_code == 200
    assert cal.json()["state"] == "CALIBRATED"

    # HR finalises.
    fin = client.post(
        f"/api/performance/reviews/{review_id}/transition",
        headers=hr_token,
        json={"to_state": "FINALISED"},
    )
    assert fin.status_code == 200
    assert fin.json()["state"] == "FINALISED"


def test_illegal_transition_returns_409(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """Skipping a state in the review workflow is rejected with 409."""
    cycle = _open_cycle(client, hr_token)
    review = _open_review(client, manager_token, cycle["id"], org["staff"].id)
    review_id = review["id"]

    response = client.post(
        f"/api/performance/reviews/{review_id}/transition",
        headers=hr_token,
        json={"to_state": "FINALISED"},
    )
    assert response.status_code == 409
    assert "Cannot transition" in response.json()["detail"]


def test_weightages_must_sum_100(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    employee_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """Self-assessment is blocked when goal weightages do not sum to 100."""
    cycle = _open_cycle(client, hr_token)
    staff_id = org["staff"].id
    review = _open_review(client, manager_token, cycle["id"], staff_id)

    # Create two goals summing to 90.
    for title, weight in [("Goal A", "50.0"), ("Goal B", "40.0")]:
        resp = client.post(
            "/api/performance/goals",
            headers=manager_token,
            json={
                "employee_id": staff_id,
                "performance_cycle_id": cycle["id"],
                "title": title,
                "weightage": weight,
            },
        )
        assert resp.status_code == 201

    response = client.post(
        f"/api/performance/reviews/{review['id']}/transition",
        headers=employee_token,
        json={"to_state": "SELF_ASSESSED"},
    )
    assert response.status_code == 422
    assert "must sum to 100" in response.json()["detail"]


def test_rankings_work(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    employee_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """Finalised reviews can be ranked within a department."""
    cycle = _open_cycle(client, hr_token)
    staff_id = org["staff"].id
    review = _open_review(client, manager_token, cycle["id"], staff_id)

    # Create a goal, self-assess, manager review, calibrate, finalise.
    client.post(
        "/api/performance/goals",
        headers=manager_token,
        json={
            "employee_id": staff_id,
            "performance_cycle_id": cycle["id"],
            "title": "Goal",
            "weightage": "100.0",
        },
    )
    for state, token in [
        ("SELF_ASSESSED", employee_token),
        ("MANAGER_REVIEWED", manager_token),
        ("CALIBRATED", hr_token),
    ]:
        client.post(
            f"/api/performance/reviews/{review['id']}/transition",
            headers=token,
            json={"to_state": state},
        )

    client.patch(
        f"/api/performance/reviews/{review['id']}",
        headers=hr_token,
        json={"final_rating": 4},
    )
    client.post(
        f"/api/performance/reviews/{review['id']}/transition",
        headers=hr_token,
        json={"to_state": "FINALISED"},
    )

    dept_id = org["department"].id
    rankings = client.get(
        "/api/performance/rankings",
        headers=manager_token,
        params={"department_id": dept_id, "cycle_id": cycle["id"]},
    )
    assert rankings.status_code == 200
    body = rankings.json()
    assert body["department_id"] == dept_id
    assert body["cycle_id"] == cycle["id"]
    assert len(body["rankings"]) >= 1
    assert body["distribution"].get("4", 0) >= 1


def test_finalised_review_cannot_be_edited(
    client: TestClient,
    hr_token: dict[str, str],
    manager_token: dict[str, str],
    employee_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """A FINALISED review rejects further edits."""
    cycle = _open_cycle(client, hr_token)
    staff_id = org["staff"].id
    review = _open_review(client, manager_token, cycle["id"], staff_id)

    client.post(
        "/api/performance/goals",
        headers=manager_token,
        json={
            "employee_id": staff_id,
            "performance_cycle_id": cycle["id"],
            "title": "Goal",
            "weightage": "100.0",
        },
    )
    for state, token in [
        ("SELF_ASSESSED", employee_token),
        ("MANAGER_REVIEWED", manager_token),
        ("CALIBRATED", hr_token),
        ("FINALISED", hr_token),
    ]:
        resp = client.post(
            f"/api/performance/reviews/{review['id']}/transition",
            headers=token,
            json={"to_state": state},
        )
        assert resp.status_code == 200, resp.text

    edit = client.patch(
        f"/api/performance/reviews/{review['id']}",
        headers=hr_token,
        json={"calibration_notes": "late note"},
    )
    assert edit.status_code == 409

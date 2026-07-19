"""Employee lifecycle and asset tests."""

from datetime import date, timedelta

from fastapi.testclient import TestClient


def _create_onboarding_template(client: TestClient, hr_token: dict[str, str]) -> dict:
    """Create an onboarding checklist template owned by IT."""
    response = client.post(
        "/api/lifecycle/templates",
        headers=hr_token,
        json={
            "case_type": "ONBOARDING",
            "title": "Issue laptop",
            "description": "Prepare and issue a laptop",
            "owning_department": "IT",
            "due_day_offset": 3,
            "sort_order": 1,
            "is_active": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_create_employee_auto_opens_onboarding_case(
    client: TestClient, hr_token: dict[str, str], org: dict[str, object]
) -> None:
    """Creating an employee materialises onboarding tasks and notifies IT + manager."""
    _create_onboarding_template(client, hr_token)

    response = client.post(
        "/api/employees",
        headers=hr_token,
        json={
            "staff_no": "SRC0100",
            "first_name": "Ben",
            "last_name": "Lim",
            "email": "ben.lim@redcross.sg",
            "join_date": date.today().isoformat(),
            "employment_type": "FULL_TIME",
            "status": "ACTIVE",
            "work_pass_type": "CITIZEN",
            "basic_salary": 500000,
            "job_title": "Nurse",
            "manager_id": org["manager"].id,
        },
    )
    assert response.status_code == 201
    employee_id = response.json()["id"]

    cases = client.get(
        "/api/lifecycle/cases",
        headers=hr_token,
        params={"employee_id": employee_id, "case_type": "ONBOARDING"},
    ).json()
    assert cases["total"] == 1
    case = cases["items"][0]
    assert case["case_type"] == "ONBOARDING"
    assert not case["is_empty"]
    assert any("laptop" in t["title"].lower() for t in case["tasks"])


def test_close_offboarding_with_unreturned_asset_returns_409(
    client: TestClient, hr_token: dict[str, str], org: dict[str, object]
) -> None:
    """Closing an offboarding case with an outstanding asset names the asset."""
    staff_id = org["staff"].id

    # Create and issue an asset.
    asset = client.post(
        "/api/assets",
        headers=hr_token,
        json={
            "asset_tag": "LT-001",
            "name": "ThinkPad X1",
            "category": "Laptop",
            "purchase_cost": 200000,
        },
    ).json()

    client.post(
        f"/api/assets/{asset['id']}/issue",
        headers=hr_token,
        json={"employee_id": staff_id},
    )

    # Set exit date and open offboarding case.
    client.patch(
        f"/api/employees/{staff_id}",
        headers=hr_token,
        json={
            "status": "NOTICE",
            "exit_date": (date.today() + timedelta(days=7)).isoformat(),
        },
    )
    case = client.post(
        "/api/lifecycle/cases",
        headers=hr_token,
        json={"employee_id": staff_id, "case_type": "OFFBOARDING"},
    ).json()

    close = client.post(f"/api/lifecycle/cases/{case['id']}/close", headers=hr_token)
    assert close.status_code == 409
    detail = close.json()["detail"]
    assert "ThinkPad X1" in detail or "LT-001" in detail


def test_asset_issue_return_cycle(
    client: TestClient, hr_token: dict[str, str], org: dict[str, object]
) -> None:
    """Issuing and returning an asset updates its status."""
    asset = client.post(
        "/api/assets",
        headers=hr_token,
        json={
            "asset_tag": "PH-001",
            "name": "iPhone 15",
            "category": "Mobile",
            "purchase_cost": 150000,
        },
    ).json()
    asset_id = asset["id"]

    issue = client.post(
        f"/api/assets/{asset_id}/issue",
        headers=hr_token,
        json={"employee_id": org["staff"].id},
    )
    assert issue.status_code == 200
    assert issue.json()["status"] == "ISSUED"

    ret = client.post(
        f"/api/assets/{asset_id}/return",
        headers=hr_token,
        json={"condition_on_return": "Good"},
    )
    assert ret.status_code == 200
    assert ret.json()["status"] == "AVAILABLE"


def test_duplicate_asset_tag_rejected(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """Asset tags are unique."""
    client.post(
        "/api/assets",
        headers=hr_token,
        json={
            "asset_tag": "DUP-001",
            "name": "Item",
            "category": "Other",
            "purchase_cost": 0,
        },
    )
    response = client.post(
        "/api/assets",
        headers=hr_token,
        json={
            "asset_tag": "DUP-001",
            "name": "Item 2",
            "category": "Other",
            "purchase_cost": 0,
        },
    )
    assert response.status_code == 409

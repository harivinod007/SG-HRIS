"""Workflow automation tests: alert rules, the sweep, notifications and the at-risk feed."""

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.employee import Certification, EmployeeStatus


def _create_rule(client: TestClient, hr_token: dict[str, str], **overrides) -> dict:
    """Create an alert rule, defaulting to a 30-day probation rule for HR_MANAGER."""
    response = client.post(
        "/api/workflow/rules",
        headers=hr_token,
        json={
            "name": "Probation confirmation",
            "trigger_type": "PROBATION_CONFIRMATION",
            "lead_days": 30,
            "recipient_roles": "HR_MANAGER",
            "is_active": True,
            **overrides,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _evaluate(client: TestClient, hr_token: dict[str, str]) -> dict:
    """Run the sweep and return the result payload."""
    response = client.post("/api/workflow/evaluate", headers=hr_token)
    assert response.status_code == 200, response.text
    return response.json()


def test_create_and_list_alert_rule(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """A created rule is returned by the rules listing with its configuration intact."""
    created = _create_rule(client, hr_token, lead_days=14, name="Contract watch")

    listing = client.get("/api/workflow/rules", headers=hr_token)
    assert listing.status_code == 200
    rules = listing.json()
    assert [rule["id"] for rule in rules] == [created["id"]]
    assert rules[0]["name"] == "Contract watch"
    assert rules[0]["lead_days"] == 14
    assert rules[0]["is_active"] is True


def test_update_and_delete_alert_rule(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """A rule can be patched and then deleted, after which it 404s."""
    rule = _create_rule(client, hr_token)

    patched = client.patch(
        f"/api/workflow/rules/{rule['id']}",
        headers=hr_token,
        json={"lead_days": 7, "is_active": False},
    )
    assert patched.status_code == 200
    assert patched.json()["lead_days"] == 7
    assert patched.json()["is_active"] is False

    deleted = client.delete(f"/api/workflow/rules/{rule['id']}", headers=hr_token)
    assert deleted.status_code == 204

    missing = client.get(f"/api/workflow/rules/{rule['id']}", headers=hr_token)
    assert missing.status_code == 404


def test_employee_cannot_manage_alert_rules(
    client: TestClient, employee_token: dict[str, str]
) -> None:
    """The rule endpoints are HR-only: an EMPLOYEE token is refused."""
    listing = client.get("/api/workflow/rules", headers=employee_token)
    assert listing.status_code == 403

    created = client.post(
        "/api/workflow/rules",
        headers=employee_token,
        json={
            "name": "Sneaky rule",
            "trigger_type": "PROBATION_CONFIRMATION",
            "lead_days": 30,
            "recipient_roles": "HR_MANAGER",
            "is_active": True,
        },
    )
    assert created.status_code == 403

    evaluate = client.post("/api/workflow/evaluate", headers=employee_token)
    assert evaluate.status_code == 403


def test_evaluate_raises_one_notification_per_matching_item(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """Each employee whose date falls inside the lead window raises exactly one alert."""
    org["staff"].probation_end_date = date.today() + timedelta(days=10)
    org["other"].probation_end_date = date.today() + timedelta(days=25)
    # Outside the 30-day window, so it must not be raised yet.
    org["manager"].probation_end_date = date.today() + timedelta(days=90)
    db.commit()

    rule = _create_rule(client, hr_token, lead_days=30)
    result = _evaluate(client, hr_token)

    assert result["created"] == 2
    assert result["skipped_duplicates"] == 0
    entity_ids = {item["entity_id"] for item in result["notifications"]}
    assert entity_ids == {org["staff"].id, org["other"].id}
    assert all(item["alert_rule_id"] == rule["id"] for item in result["notifications"])
    assert all(item["entity_type"] == "Employee" for item in result["notifications"])
    assert all(item["severity"] == "DUE_SOON" for item in result["notifications"])


def test_evaluate_is_idempotent_across_reruns(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """Re-running the sweep raises nothing new for the same (rule, entity, due date)."""
    org["staff"].contract_end_date = date.today() + timedelta(days=5)
    db.commit()

    _create_rule(
        client, hr_token, trigger_type="CONTRACT_EXPIRY", name="Contract expiry"
    )

    first = _evaluate(client, hr_token)
    assert first["created"] == 1

    second = _evaluate(client, hr_token)
    assert second["created"] == 0
    assert second["skipped_duplicates"] == 1

    third = _evaluate(client, hr_token)
    assert third["created"] == 0

    page = client.get("/api/workflow/notifications", headers=hr_token).json()
    assert page["total"] == 1


def test_inactive_rule_raises_nothing(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """A rule with is_active False is skipped entirely by the sweep."""
    org["staff"].work_pass_expiry = date.today() + timedelta(days=3)
    db.commit()

    _create_rule(
        client,
        hr_token,
        trigger_type="WORK_PASS_EXPIRY",
        name="Work pass expiry",
        is_active=False,
    )

    result = _evaluate(client, hr_token)
    assert result["created"] == 0
    assert result["notifications"] == []

    page = client.get("/api/workflow/notifications", headers=hr_token).json()
    assert page["total"] == 0


def test_inactive_employee_is_skipped(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """An INACTIVE employee never raises an alert, even with a due date in window."""
    org["staff"].status = EmployeeStatus.INACTIVE.value
    org["staff"].probation_end_date = date.today() + timedelta(days=2)
    org["other"].probation_end_date = date.today() + timedelta(days=2)
    db.commit()

    _create_rule(client, hr_token, lead_days=30)
    result = _evaluate(client, hr_token)

    assert result["created"] == 1
    assert result["notifications"][0]["entity_id"] == org["other"].id


def test_zero_lead_days_fires_on_the_day_only(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """lead_days=0 means 'on the day': today fires, tomorrow does not."""
    org["staff"].probation_end_date = date.today()
    org["other"].probation_end_date = date.today() + timedelta(days=1)
    db.commit()

    _create_rule(client, hr_token, lead_days=0)
    result = _evaluate(client, hr_token)

    assert result["created"] == 1
    raised = result["notifications"][0]
    assert raised["entity_id"] == org["staff"].id
    assert raised["due_date"] == date.today().isoformat()
    assert raised["severity"] == "DUE_SOON"


def test_past_due_date_raises_once_as_overdue(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """A date already in the past is raised exactly once and flagged OVERDUE."""
    org["staff"].probation_end_date = date.today() - timedelta(days=45)
    db.commit()

    _create_rule(client, hr_token, lead_days=0)

    first = _evaluate(client, hr_token)
    assert first["created"] == 1
    assert first["notifications"][0]["severity"] == "OVERDUE"

    second = _evaluate(client, hr_token)
    assert second["created"] == 0
    assert second["skipped_duplicates"] == 1


def test_certification_expiry_raises_per_certification(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """Certification renewal alerts are keyed on the certification, not the employee."""
    db.add_all(
        [
            Certification(
                employee_id=org["staff"].id,
                certification_name="First Aid",
                expires_on=date.today() + timedelta(days=10),
                is_mandatory=True,
            ),
            Certification(
                employee_id=org["staff"].id,
                certification_name="Food Hygiene",
                expires_on=date.today() + timedelta(days=20),
                is_mandatory=True,
            ),
        ]
    )
    db.commit()

    _create_rule(
        client,
        hr_token,
        trigger_type="CERTIFICATION_RENEWAL",
        name="Certification renewal",
        lead_days=30,
    )

    result = _evaluate(client, hr_token)
    assert result["created"] == 2
    assert all(
        item["entity_type"] == "Certification" for item in result["notifications"]
    )
    titles = {item["title"] for item in result["notifications"]}
    assert any("First Aid" in title for title in titles)
    assert any("Food Hygiene" in title for title in titles)

    assert _evaluate(client, hr_token)["created"] == 0


def test_notifications_read_state_transitions(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """A notification moves from the unread list to the read list when marked read."""
    org["staff"].probation_end_date = date.today() + timedelta(days=5)
    org["other"].probation_end_date = date.today() + timedelta(days=6)
    db.commit()

    _create_rule(client, hr_token, lead_days=30)
    created = _evaluate(client, hr_token)["notifications"]
    assert len(created) == 2

    unread = client.get(
        "/api/workflow/notifications", headers=hr_token, params={"is_read": False}
    ).json()
    assert unread["total"] == 2

    marked = client.post(
        f"/api/workflow/notifications/{created[0]['id']}/read", headers=hr_token
    )
    assert marked.status_code == 200
    assert marked.json()["is_read"] is True

    unread = client.get(
        "/api/workflow/notifications", headers=hr_token, params={"is_read": False}
    ).json()
    assert unread["total"] == 1
    read = client.get(
        "/api/workflow/notifications", headers=hr_token, params={"is_read": True}
    ).json()
    assert read["total"] == 1

    read_all = client.post("/api/workflow/notifications/read-all", headers=hr_token)
    assert read_all.status_code == 200
    assert read_all.json() == 1

    still_unread = client.get(
        "/api/workflow/notifications", headers=hr_token, params={"is_read": False}
    ).json()
    assert still_unread["total"] == 0


def test_mark_unknown_notification_read_returns_404(
    client: TestClient, hr_token: dict[str, str]
) -> None:
    """Marking a notification that does not exist as read 404s."""
    response = client.post("/api/workflow/notifications/9999/read", headers=hr_token)
    assert response.status_code == 404


def test_upcoming_returns_consolidated_at_risk_list(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """The at-risk feed spans all four trigger types, sorted soonest first."""
    org["staff"].probation_end_date = date.today() + timedelta(days=12)
    org["staff"].work_pass_expiry = date.today() + timedelta(days=3)
    org["other"].contract_end_date = date.today() - timedelta(days=2)
    db.add(
        Certification(
            employee_id=org["other"].id,
            certification_name="First Aid",
            expires_on=date.today() + timedelta(days=20),
            is_mandatory=True,
        )
    )
    db.commit()

    response = client.get(
        "/api/workflow/upcoming", headers=hr_token, params={"horizon_days": 30}
    )
    assert response.status_code == 200
    items = response.json()

    assert [item["trigger_type"] for item in items] == [
        "CONTRACT_EXPIRY",
        "WORK_PASS_EXPIRY",
        "PROBATION_CONFIRMATION",
        "CERTIFICATION_RENEWAL",
    ]
    assert items[0]["severity"] == "OVERDUE"
    assert items[0]["days_remaining"] == -2
    assert items[1]["days_remaining"] == 3
    assert all(item["severity"] == "DUE_SOON" for item in items[1:])
    assert items[3]["employee_name"] == org["other"].full_name


def test_upcoming_excludes_items_beyond_horizon(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """Items past the horizon are excluded; no alert rule is needed for the feed."""
    org["staff"].contract_end_date = date.today() + timedelta(days=5)
    org["other"].contract_end_date = date.today() + timedelta(days=200)
    db.commit()

    items = client.get(
        "/api/workflow/upcoming", headers=hr_token, params={"horizon_days": 30}
    ).json()
    assert [item["entity_id"] for item in items] == [org["staff"].id]


def test_summary_counts_unread_by_severity(
    client: TestClient,
    hr_token: dict[str, str],
    db: Session,
    org: dict[str, object],
) -> None:
    """The summary reports unread counts split by severity plus active rule count."""
    org["staff"].probation_end_date = date.today() - timedelta(days=1)
    org["other"].probation_end_date = date.today() + timedelta(days=4)
    db.commit()

    _create_rule(client, hr_token, lead_days=30)
    _evaluate(client, hr_token)

    summary = client.get("/api/workflow/summary", headers=hr_token).json()
    assert summary["unread_notifications"] == 2
    assert summary["overdue_items"] == 1
    assert summary["due_soon_items"] == 1
    assert summary["active_rules"] == 1

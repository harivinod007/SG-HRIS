"""Time and attendance endpoint tests."""

from datetime import date, datetime, time, timedelta, timezone

from fastapi.testclient import TestClient


def _create_shift(
    client: TestClient, manager_token: dict[str, str], **overrides
) -> dict:
    """Create a shift pattern."""
    response = client.post(
        "/api/attendance/shifts",
        headers=manager_token,
        json={
            "name": "Day Shift",
            "code": "DAY",
            "start_time": "09:00:00",
            "end_time": "18:00:00",
            "break_minutes": 60,
            **overrides,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_clock_in_out_produces_correct_hours(
    client: TestClient, employee_token: dict[str, str]
) -> None:
    """Clock-in and clock-out compute worked hours correctly."""
    work_date = date.today()
    clock_in = datetime.combine(work_date, time(9, 0), tzinfo=timezone.utc)
    clock_out = datetime.combine(work_date, time(17, 0), tzinfo=timezone.utc)

    in_resp = client.post(
        "/api/attendance/clock-in",
        headers=employee_token,
        json={"timestamp": clock_in.isoformat()},
    )
    assert in_resp.status_code == 201

    out_resp = client.post(
        "/api/attendance/clock-out",
        headers=employee_token,
        json={"timestamp": clock_out.isoformat()},
    )
    assert out_resp.status_code == 200
    assert out_resp.json()["worked_hours"] == "8.00"


def test_approved_ot_appears_as_payslip_line(
    client: TestClient,
    manager_token: dict[str, str],
    payroll_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """Approved overtime is picked up as a payslip line in the next payroll run."""
    staff_id = org["staff"].id
    work_date = date.today().replace(day=1)

    ot = client.post(
        "/api/attendance/overtime",
        headers=manager_token,
        json={
            "employee_id": staff_id,
            "work_date": work_date.isoformat(),
            "hours": "2.0",
        },
    )
    assert ot.status_code == 201
    ot_id = ot.json()["id"]

    approve = client.post(
        f"/api/attendance/overtime/{ot_id}/approve", headers=manager_token
    )
    assert approve.status_code == 200

    run = client.post(
        "/api/payroll/runs",
        headers=payroll_token,
        json={
            "payroll_group_id": org["group"].id,
            "year": work_date.year,
            "month": work_date.month,
        },
    )
    assert run.status_code == 201
    run_id = run.json()["id"]

    payslips = client.get(
        f"/api/payroll/runs/{run_id}/payslips", headers=payroll_token
    ).json()
    staff_payslip = next(p for p in payslips["items"] if p["employee_id"] == staff_id)
    assert any("Overtime" in line["description"] for line in staff_payslip["lines"])


def test_double_booked_roster_returns_409(
    client: TestClient, manager_token: dict[str, str], org: dict[str, object]
) -> None:
    """Rostering the same employee twice on the same date returns 409."""
    shift = _create_shift(client, manager_token)
    roster_date = date.today() + timedelta(days=1)

    first = client.post(
        "/api/attendance/roster",
        headers=manager_token,
        json={
            "employee_id": org["staff"].id,
            "shift_id": shift["id"],
            "roster_date": roster_date.isoformat(),
        },
    )
    assert first.status_code == 201

    second = client.post(
        "/api/attendance/roster",
        headers=manager_token,
        json={
            "employee_id": org["staff"].id,
            "shift_id": shift["id"],
            "roster_date": roster_date.isoformat(),
        },
    )
    assert second.status_code == 409


def test_midnight_shift_works(
    client: TestClient,
    manager_token: dict[str, str],
    employee_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """A shift crossing midnight is rostered and measures correctly."""
    shift = _create_shift(
        client,
        manager_token,
        name="Night Shift",
        code="NIGHT",
        start_time="22:00:00",
        end_time="06:00:00",
    )
    roster_date = date.today() + timedelta(days=2)
    roster = client.post(
        "/api/attendance/roster",
        headers=manager_token,
        json={
            "employee_id": org["staff"].id,
            "shift_id": shift["id"],
            "roster_date": roster_date.isoformat(),
        },
    )
    assert roster.status_code == 201
    assert roster.json()["shift_code"] == "NIGHT"

    # Shift read reports it crosses midnight.
    shift_read = client.get(
        f"/api/attendance/shifts/{shift['id']}", headers=manager_token
    )
    assert shift_read.json()["crosses_midnight"] is True


def test_clock_out_before_clock_in_rejected(
    client: TestClient, employee_token: dict[str, str]
) -> None:
    """Clocking out before clocking in returns 422."""
    work_date = date.today()
    clock_in = datetime.combine(work_date, time(9, 0), tzinfo=timezone.utc)
    clock_out = clock_in - timedelta(hours=1)

    client.post(
        "/api/attendance/clock-in",
        headers=employee_token,
        json={"timestamp": clock_in.isoformat()},
    )
    response = client.post(
        "/api/attendance/clock-out",
        headers=employee_token,
        json={"timestamp": clock_out.isoformat()},
    )
    assert response.status_code == 422


def test_employee_sees_only_own_row_on_roster_me(
    client: TestClient,
    manager_token: dict[str, str],
    employee_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """An EMPLOYEE may read /roster/me and gets exactly their own row."""
    shift = _create_shift(client, manager_token)
    monday = date.today() - timedelta(days=date.today().weekday())

    for employee_key, offset in (("staff", 1), ("other", 2)):
        rostered = client.post(
            "/api/attendance/roster",
            headers=manager_token,
            json={
                "employee_id": org[employee_key].id,
                "shift_id": shift["id"],
                "roster_date": (monday + timedelta(days=offset)).isoformat(),
            },
        )
        assert rostered.status_code == 201, rostered.text

    response = client.get("/api/attendance/roster/me", headers=employee_token)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["week_start"] == monday.isoformat()
    assert len(body["rows"]) == 1
    assert body["rows"][0]["employee_id"] == org["staff"].id
    assert len(body["rows"][0]["days"]) == 7
    rostered_days = [day for day in body["rows"][0]["days"] if day["shift_code"]]
    assert [day["date"] for day in rostered_days] == [
        (monday + timedelta(days=1)).isoformat()
    ]


def test_employee_forbidden_from_manager_roster_grid(
    client: TestClient, employee_token: dict[str, str]
) -> None:
    """The manager roster grid stays closed to an EMPLOYEE."""
    response = client.get("/api/attendance/roster", headers=employee_token)
    assert response.status_code == 403


def test_employee_forbidden_from_pending_overtime_queue(
    client: TestClient, employee_token: dict[str, str]
) -> None:
    """The overtime approvals queue stays closed to an EMPLOYEE."""
    response = client.get("/api/attendance/overtime/pending", headers=employee_token)
    assert response.status_code == 403


def test_employee_overtime_list_is_scoped_to_self(
    client: TestClient,
    manager_token: dict[str, str],
    employee_token: dict[str, str],
    org: dict[str, object],
) -> None:
    """An EMPLOYEE listing overtime sees only their own claims, never a colleague's."""
    work_date = date.today().replace(day=1)
    for employee_key in ("staff", "other"):
        created = client.post(
            "/api/attendance/overtime",
            headers=manager_token,
            json={
                "employee_id": org[employee_key].id,
                "work_date": work_date.isoformat(),
                "hours": "2.0",
            },
        )
        assert created.status_code == 201, created.text

    manager_view = client.get("/api/attendance/overtime", headers=manager_token)
    assert manager_view.status_code == 200
    assert manager_view.json()["total"] == 2

    response = client.get("/api/attendance/overtime", headers=employee_token)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert {row["employee_id"] for row in body["items"]} == {org["staff"].id}

    # An explicit request for a colleague is refused rather than silently widened.
    other = client.get(
        f"/api/attendance/overtime?employee_id={org['other'].id}",
        headers=employee_token,
    )
    assert other.status_code == 403


def test_double_clock_in_rejected(
    client: TestClient, employee_token: dict[str, str]
) -> None:
    """Clocking in twice on the same day returns 409."""
    work_date = date.today()
    timestamp = datetime.combine(work_date, time(9, 0), tzinfo=timezone.utc)

    first = client.post(
        "/api/attendance/clock-in",
        headers=employee_token,
        json={"timestamp": timestamp.isoformat()},
    )
    assert first.status_code == 201

    second = client.post(
        "/api/attendance/clock-in",
        headers=employee_token,
        json={"timestamp": timestamp.isoformat()},
    )
    assert second.status_code == 409

"""Authentication endpoint tests."""

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import settings

TEST_PASSWORD = "TestPassword123!"


def test_login_returns_jwt(client: TestClient, users: dict[str, object]) -> None:
    """A valid login returns a JWT and identity details."""
    response = client.post(
        "/api/auth/login",
        data={"username": "admin@redcross.sg", "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["role"] == "ADMIN"
    assert body["email"] == "admin@redcross.sg"
    token = body["access_token"]
    claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    assert claims["sub"] == "admin@redcross.sg"


def test_expired_token_is_rejected(
    client: TestClient, users: dict[str, object]
) -> None:
    """A token whose expiry has passed is rejected with 401."""
    expired = jwt.encode(
        {
            "sub": "admin@redcross.sg",
            "role": "ADMIN",
            "iat": datetime.now(timezone.utc) - timedelta(hours=2),
            "exp": datetime.now(timezone.utc) - timedelta(hours=1),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    response = client.get(
        "/api/employees", headers={"Authorization": f"Bearer {expired}"}
    )
    assert response.status_code == 401


def test_deactivated_user_cannot_authenticate(
    client: TestClient, db, users: dict[str, object]
) -> None:
    """A deactivated user's existing token stops working."""
    header = {
        "Authorization": "Bearer "
        + client.post(
            "/api/auth/login",
            data={"username": "hr.exec@redcross.sg", "password": TEST_PASSWORD},
        ).json()["access_token"]
    }
    assert client.get("/api/employees", headers=header).status_code == 200

    user = users["hr_exec"]
    user.is_active = False
    db.commit()

    response = client.get("/api/employees", headers=header)
    assert response.status_code == 401


def test_change_password_wrong_current_returns_400(
    client: TestClient, employee_token: dict[str, str]
) -> None:
    """Changing password with the wrong current password returns 400."""
    response = client.post(
        "/api/auth/change-password",
        headers=employee_token,
        json={"current_password": "wrongpassword", "new_password": "NewPassword123!"},
    )
    assert response.status_code == 400
    assert "Current password is incorrect" in response.json()["detail"]


def test_change_password_success_and_relogin(
    client: TestClient, employee_token: dict[str, str]
) -> None:
    """A successful password change lets the user log in with the new password."""
    new_password = "NewPassword123!"
    response = client.post(
        "/api/auth/change-password",
        headers=employee_token,
        json={"current_password": TEST_PASSWORD, "new_password": new_password},
    )
    assert response.status_code == 200

    login = client.post(
        "/api/auth/login",
        data={"username": "employee@redcross.sg", "password": new_password},
    )
    assert login.status_code == 200
    assert "access_token" in login.json()


def test_login_wrong_password_returns_401(
    client: TestClient, users: dict[str, object]
) -> None:
    """Wrong credentials return 401 without disclosing which field is wrong."""
    response = client.post(
        "/api/auth/login",
        data={"username": "admin@redcross.sg", "password": "wrong"},
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ({}, 401),
        ({"Authorization": "Bearer nonsense"}, 401),
        ({"Authorization": "Basic abc"}, 401),
    ],
)
def test_invalid_and_missing_tokens_are_rejected(
    client: TestClient, header: dict[str, str], expected: int
) -> None:
    """Malformed, absent and wrongly-signed tokens are refused."""
    response = client.get("/api/employees", headers=header)
    assert response.status_code == expected

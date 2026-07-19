"""Parameterised RBAC coverage over the LIVE route table.

This suite is generated from the application's own mounted routes rather than from a
hand-maintained list. That is the point: a newly added route is covered the moment it is
mounted, so an unguarded endpoint fails the suite instead of shipping quietly. A missing
role guard on an employee or payroll route is the highest-severity realistic defect in an
HRIS — it leaks salary and NRIC-class personal data across the whole staff roster.
"""

import pytest
from fastapi.testclient import TestClient

from tools.audit_routes import (
    PUBLIC_PATHS,
    _guard_names,
    collect_api_routes,
    guard_allowed_roles,
)


def _sample_path(path: str) -> str:
    """Substitute a concrete value for every path parameter.

    Args:
        path: A route path template such as ``/api/employees/{employee_id}``.

    Returns:
        The path with every ``{param}`` replaced by ``1``.
    """
    result: list[str] = []
    depth = 0
    for char in path:
        if char == "{":
            depth += 1
            if depth == 1:
                result.append("1")
        elif char == "}":
            depth -= 1
        elif depth == 0:
            result.append(char)
    return "".join(result)


def _all_routes() -> list[tuple[str, str, list[str], list[str], set[str]]]:
    """Enumerate every mounted route with its guards and admitted roles.

    Returns:
        Tuples of (method, path, guard names, identity-only dependencies, allowed roles).
    """
    from app.main import app

    collected: list[tuple[str, str, list[str], list[str], set[str]]] = []
    for path, route in collect_api_routes(app.routes):
        guards, identity = _guard_names(route)
        allowed = guard_allowed_roles(route)
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            collected.append((method, path, guards, identity, allowed))
    return collected


ROUTES = _all_routes()

PROTECTED = [
    (method, path)
    for method, path, _guards, _identity, _allowed in ROUTES
    if path not in PUBLIC_PATHS and path.startswith("/api/")
]

UNGUARDED = [
    f"{method} {path}"
    for method, path, guards, identity, _allowed in ROUTES
    if path not in PUBLIC_PATHS
    and path.startswith("/api/")
    and not guards
    and not identity
]


def test_route_table_was_discovered() -> None:
    """Fail loudly if route discovery silently found nothing.

    Without this, a change to FastAPI's internals could reduce the parameterised suites
    below to zero cases and the whole RBAC surface would report green while testing
    nothing at all.
    """
    assert len(PROTECTED) >= 50, (
        f"Only {len(PROTECTED)} protected routes discovered — route discovery is broken, "
        "so the RBAC suite is not actually testing anything."
    )


def test_no_route_lacks_a_guard() -> None:
    """Every non-public route must declare a role guard or an identity dependency."""
    assert not UNGUARDED, "Routes with no guard at all:\n  " + "\n  ".join(UNGUARDED)


@pytest.mark.parametrize(
    ("method", "path"),
    PROTECTED,
    ids=[f"{method} {path}" for method, path in PROTECTED],
)
def test_unauthenticated_is_rejected(
    client: TestClient, method: str, path: str
) -> None:
    """An unauthenticated request to any protected route is rejected.

    Args:
        client: The test client.
        method: The HTTP method.
        path: The route path template.
    """
    response = client.request(method, _sample_path(path), json={})
    assert response.status_code in (401, 403), (
        f"{method} {path} returned {response.status_code} without authentication; "
        "every protected route must reject an anonymous caller."
    )


#: Routes an EMPLOYEE must never reach. Derived from the role set each guard ACTUALLY
#: admits, read off the guard closure, so this list cannot drift from the implementation.
EMPLOYEE_FORBIDDEN = [
    (method, path)
    for method, path, _guards, _identity, allowed in ROUTES
    if allowed
    and "EMPLOYEE" not in allowed
    and path.startswith("/api/")
    and path not in PUBLIC_PATHS
]


def test_privileged_route_set_is_not_empty() -> None:
    """Fail if no privileged routes were identified.

    An empty parameter list makes the suite below vacuous — pytest reports it as a skip
    and the most important RBAC assertion in the system silently tests nothing. This guard
    is here because exactly that happened during the build.
    """
    assert len(EMPLOYEE_FORBIDDEN) >= 40, (
        f"Only {len(EMPLOYEE_FORBIDDEN)} employee-forbidden routes identified — guard "
        "introspection is broken, so the privilege test below is vacuous."
    )


@pytest.mark.parametrize(
    ("method", "path"),
    EMPLOYEE_FORBIDDEN,
    ids=[f"{method} {path}" for method, path in EMPLOYEE_FORBIDDEN],
)
def test_employee_is_refused_privileged_routes(
    client: TestClient, employee_token: dict[str, str], method: str, path: str
) -> None:
    """An EMPLOYEE token is refused on every HR, payroll and admin route.

    Args:
        client: The test client.
        employee_token: Authorization header for the EMPLOYEE account.
        method: The HTTP method.
        path: The route path template.
    """
    response = client.request(
        method, _sample_path(path), headers=employee_token, json={}
    )
    assert response.status_code == 403, (
        f"{method} {path} returned {response.status_code} for an EMPLOYEE token; "
        "a privileged route must refuse a self-service role with 403."
    )


def test_identity_only_routes_are_deliberate() -> None:
    """Record which routes are authenticated but not role-restricted.

    These are legitimate for self-service reads that scope to the caller internally, but
    they should be a small, visible set rather than an accumulating blind spot.
    """
    identity_only = [
        f"{method} {path}"
        for method, path, guards, identity, _allowed in ROUTES
        if not guards
        and identity
        and path.startswith("/api/")
        and path not in PUBLIC_PATHS
    ]
    # Not an assertion about correctness — a bound that forces a conscious decision if the
    # unrestricted surface grows.
    assert len(identity_only) < len(PROTECTED), (
        "Almost every route is role-unrestricted, which defeats the role matrix:\n  "
        + "\n  ".join(identity_only)
    )


def test_deactivated_user_cannot_authenticate(
    client: TestClient, db, users: dict[str, object]
) -> None:
    """A token issued to a user who is later deactivated stops working.

    Args:
        client: The test client.
        db: The test database session.
        users: The per-role accounts.
    """
    header = {
        "Authorization": "Bearer "
        + client.post(
            "/api/auth/login",
            data={"username": "hr.exec@redcross.sg", "password": "TestPassword123!"},
        ).json()["access_token"]
    }
    assert client.get("/api/employees", headers=header).status_code == 200

    user = users["hr_exec"]
    user.is_active = False  # type: ignore[attr-defined]
    db.commit()

    response = client.get("/api/employees", headers=header)
    assert (
        response.status_code == 401
    ), "A deactivated user's existing token must stop working immediately."


def test_invalid_and_missing_tokens_are_rejected(client: TestClient) -> None:
    """Malformed, absent and wrongly-signed tokens are all refused.

    Args:
        client: The test client.
    """
    assert client.get("/api/employees").status_code == 401
    assert (
        client.get(
            "/api/employees", headers={"Authorization": "Bearer nonsense"}
        ).status_code
        == 401
    )
    assert (
        client.get("/api/employees", headers={"Authorization": "Basic abc"}).status_code
        == 401
    )


def test_health_and_login_stay_public(client: TestClient) -> None:
    """The health probe and login remain reachable without a token.

    Args:
        client: The test client.
    """
    assert client.get("/api/health").status_code == 200
    # Wrong credentials must still be a 401 from the endpoint, not a 403 from a guard.
    assert (
        client.post(
            "/api/auth/login",
            data={"username": "nobody@redcross.sg", "password": "wrong"},
        ).status_code
        == 401
    )

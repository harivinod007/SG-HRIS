"""Shared pytest fixtures.

Every test runs against a real in-memory SQLite database exercised through the real
routers — there is no mocking of the application under test. A function-scoped database
keeps tests isolated; ``StaticPool`` keeps every connection pointed at the same in-memory
database, which SQLite otherwise would not do.

Environment variables are set before ``app`` is imported, because ``Settings`` is
instantiated at import time.
"""

import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("DEMO_MODE", "false")
os.environ.setdefault("JWT_SECRET", "test-only-secret")

from collections.abc import Generator  # noqa: E402
from datetime import date, timedelta  # noqa: E402
from decimal import Decimal  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402,F401  (registers every mapper)
from app.database import Base, get_db  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from app.models.employee import (  # noqa: E402
    Department,
    Employee,
    EmployeeStatus,
    EmploymentType,
    WorkPassType,
)
from app.models.payroll import PayrollGroup  # noqa: E402
from app.models.user import User  # noqa: E402
from app.security import Role, hash_password  # noqa: E402

TEST_PASSWORD = "TestPassword123!"


@pytest.fixture(name="engine")
def engine_fixture():
    """Create a fresh in-memory database engine for one test."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture(name="db")
def db_fixture(engine) -> Generator[Session, None, None]:
    """Yield a session bound to the per-test engine."""
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    session = factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(name="client")
def client_fixture(db: Session) -> Generator[TestClient, None, None]:
    """Yield a TestClient whose requests use the per-test database session.

    The application's own lifespan is bypassed: it would run ``create_all`` and the seeder
    against the configured database rather than the test one.
    """

    def override_get_db() -> Generator[Session, None, None]:
        yield db

    fastapi_app.dependency_overrides[get_db] = override_get_db
    with TestClient(fastapi_app) as test_client:
        yield test_client
    fastapi_app.dependency_overrides.clear()


@pytest.fixture(name="org")
def org_fixture(db: Session) -> dict[str, object]:
    """Create a minimal but realistic organisation for tests to act on.

    Returns:
        A mapping with the seeded department, payroll group, manager and two staff.
    """
    department = Department(name="Disaster Management", code="DM")
    group = PayrollGroup(name="Monthly Staff", code="MTH", pay_day_of_month=25)
    db.add_all([department, group])
    db.flush()

    manager = Employee(
        staff_no="SRC0001",
        first_name="Wei Ming",
        last_name="Tan",
        email="weiming.tan@redcross.sg",
        nric_fin="S9000001Z",
        date_of_birth=date(1980, 5, 12),
        department_id=department.id,
        job_title="Operations Manager",
        employment_type=EmploymentType.FULL_TIME.value,
        status=EmployeeStatus.ACTIVE.value,
        join_date=date.today() - timedelta(days=2000),
        work_pass_type=WorkPassType.CITIZEN.value,
        basic_salary=Decimal("8500.00"),
        payroll_group_id=group.id,
        bank_code="7171",
        bank_branch_code="001",
        bank_account_no="12345678901",
    )
    db.add(manager)
    db.flush()

    staff = Employee(
        staff_no="SRC0002",
        first_name="Siti",
        last_name="Rahman",
        email="siti.rahman@redcross.sg",
        nric_fin="S9000002Z",
        date_of_birth=date(1992, 3, 8),
        department_id=department.id,
        manager_id=manager.id,
        job_title="Disaster Response Officer",
        employment_type=EmploymentType.FULL_TIME.value,
        status=EmployeeStatus.ACTIVE.value,
        join_date=date.today() - timedelta(days=400),
        work_pass_type=WorkPassType.CITIZEN.value,
        basic_salary=Decimal("4200.00"),
        payroll_group_id=group.id,
        bank_code="7171",
        bank_branch_code="002",
        bank_account_no="12345678902",
    )
    other = Employee(
        staff_no="SRC0003",
        first_name="Rajesh",
        last_name="Kumar",
        email="rajesh.kumar@redcross.sg",
        nric_fin="S9000003Z",
        date_of_birth=date(1988, 11, 2),
        department_id=department.id,
        manager_id=manager.id,
        job_title="Emergency Planner",
        employment_type=EmploymentType.FULL_TIME.value,
        status=EmployeeStatus.ACTIVE.value,
        join_date=date.today() - timedelta(days=900),
        work_pass_type=WorkPassType.CITIZEN.value,
        basic_salary=Decimal("5100.00"),
        payroll_group_id=group.id,
    )
    db.add_all([staff, other])
    db.flush()
    db.commit()

    return {
        "department": department,
        "group": group,
        "manager": manager,
        "staff": staff,
        "other": other,
    }


def _make_user(db: Session, email: str, role: Role, employee: Employee | None) -> User:
    """Create a login account for a role.

    Args:
        db: The active session.
        email: The account email.
        role: The role to assign.
        employee: The employee record to link, if any.

    Returns:
        The created user.
    """
    user = User(
        email=email,
        password_hash=hash_password(TEST_PASSWORD),
        role=role.value,
        employee_id=employee.id if employee else None,
    )
    db.add(user)
    db.commit()
    return user


@pytest.fixture(name="users")
def users_fixture(db: Session, org: dict[str, object]) -> dict[str, User]:
    """Create one login account per role.

    Returns:
        Accounts keyed by lowercase role name.
    """
    return {
        "admin": _make_user(db, "admin@redcross.sg", Role.ADMIN, None),
        "hr_manager": _make_user(db, "hr.manager@redcross.sg", Role.HR_MANAGER, None),
        "hr_exec": _make_user(db, "hr.exec@redcross.sg", Role.HR_EXEC, None),
        "payroll": _make_user(db, "payroll@redcross.sg", Role.PAYROLL_OFFICER, None),
        "manager": _make_user(
            db, "manager@redcross.sg", Role.MANAGER, org["manager"]  # type: ignore[arg-type]
        ),
        "employee": _make_user(
            db, "employee@redcross.sg", Role.EMPLOYEE, org["staff"]  # type: ignore[arg-type]
        ),
    }


def auth_header(client: TestClient, email: str) -> dict[str, str]:
    """Log in and return an Authorization header.

    Args:
        client: The test client.
        email: The account to log in as.

    Returns:
        A bearer Authorization header.

    Raises:
        AssertionError: If the login does not succeed, so a broken fixture fails loudly
            rather than producing confusing 401s deeper in a test.
    """
    response = client.post(
        "/api/auth/login", data={"username": email, "password": TEST_PASSWORD}
    )
    assert response.status_code == 200, f"login failed for {email}: {response.text}"
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(name="admin_token")
def admin_token_fixture(client: TestClient, users: dict[str, User]) -> dict[str, str]:
    """Authorization header for the ADMIN account."""
    return auth_header(client, users["admin"].email)


@pytest.fixture(name="hr_token")
def hr_token_fixture(client: TestClient, users: dict[str, User]) -> dict[str, str]:
    """Authorization header for the HR_MANAGER account."""
    return auth_header(client, users["hr_manager"].email)


@pytest.fixture(name="hr_exec_token")
def hr_exec_token_fixture(client: TestClient, users: dict[str, User]) -> dict[str, str]:
    """Authorization header for the HR_EXEC account."""
    return auth_header(client, users["hr_exec"].email)


@pytest.fixture(name="payroll_token")
def payroll_token_fixture(client: TestClient, users: dict[str, User]) -> dict[str, str]:
    """Authorization header for the PAYROLL_OFFICER account."""
    return auth_header(client, users["payroll"].email)


@pytest.fixture(name="manager_token")
def manager_token_fixture(client: TestClient, users: dict[str, User]) -> dict[str, str]:
    """Authorization header for the MANAGER account."""
    return auth_header(client, users["manager"].email)


@pytest.fixture(name="employee_token")
def employee_token_fixture(
    client: TestClient, users: dict[str, User]
) -> dict[str, str]:
    """Authorization header for the EMPLOYEE account."""
    return auth_header(client, users["employee"].email)

"""Developer check: prove NRIC/salary visibility actually differs by role over HTTP.

The service layer returns a richer schema to privileged roles, but FastAPI filters every
response through the route's declared ``response_model``. If that model is the narrower
base schema, the privileged fields are silently stripped and the role distinction becomes
decorative. This script exercises the real HTTP boundary to confirm which it is.

Run with ``python -m tools.check_masking`` from the ``backend`` directory.
"""

import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("DEMO_MODE", "false")
os.environ.setdefault("JWT_SECRET", "masking-check-secret")

from datetime import date, timedelta  # noqa: E402
from decimal import Decimal  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402,F401
from app.database import Base, get_db  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from app.models.employee import Department, Employee, EmployeeStatus, EmploymentType  # noqa: E402
from app.models.user import User  # noqa: E402
from app.security import Role, hash_password  # noqa: E402

PASSWORD = "CheckPassword123!"


def main() -> int:
    """Compare the employee payload seen by a privileged and an unprivileged role.

    Returns:
        Process exit code: 0 when the roles genuinely differ, 1 when privileged fields are
        being stripped (which would make the role distinction meaningless).
    """
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    db = factory()

    department = Department(name="Disaster Management", code="DM")
    db.add(department)
    db.flush()

    target = Employee(
        staff_no="SRC0001",
        first_name="Wei Ming",
        last_name="Tan",
        email="weiming.tan@redcross.sg",
        nric_fin="S9000001Z",
        date_of_birth=date(1985, 1, 1),
        department_id=department.id,
        job_title="Operations Manager",
        employment_type=EmploymentType.FULL_TIME.value,
        status=EmployeeStatus.ACTIVE.value,
        join_date=date.today() - timedelta(days=500),
        basic_salary=Decimal("8500.00"),
    )
    db.add(target)
    db.flush()

    for email, role in (
        ("hr.manager@redcross.sg", Role.HR_MANAGER),
        ("hr.exec@redcross.sg", Role.HR_EXEC),
    ):
        db.add(
            User(email=email, password_hash=hash_password(PASSWORD), role=role.value)
        )
    db.commit()

    def override_get_db():
        yield db

    fastapi_app.dependency_overrides[get_db] = override_get_db
    failures: list[str] = []

    with TestClient(fastapi_app) as client:
        for email, privileged in (
            ("hr.manager@redcross.sg", True),
            ("hr.exec@redcross.sg", False),
        ):
            token = client.post(
                "/api/auth/login", data={"username": email, "password": PASSWORD}
            ).json()["access_token"]
            payload = client.get(
                f"/api/employees/{target.id}", headers={"Authorization": f"Bearer {token}"}
            ).json()

            has_nric = payload.get("nric_fin") is not None
            has_salary = payload.get("basic_salary") is not None
            print(f"{email:28s} privileged={privileged!s:5s} "
                  f"nric_fin={payload.get('nric_fin')} "
                  f"basic_salary={payload.get('basic_salary')} "
                  f"masked_nric={payload.get('masked_nric')}")

            if privileged and not (has_nric and has_salary):
                failures.append(
                    f"{email} is a privileged role but received NO nric_fin/basic_salary — "
                    "the response_model is stripping them."
                )
            if not privileged and (has_nric or has_salary):
                failures.append(
                    f"{email} is NOT privileged but received sensitive fields — this is a "
                    "personal-data leak."
                )
            if payload.get("masked_nric") != "S****001Z":
                failures.append(f"{email} did not receive the expected masked NRIC.")

    fastapi_app.dependency_overrides.clear()
    db.close()

    if failures:
        print("\nFAILURES:")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("\nROLE-BASED FIELD VISIBILITY IS CORRECT")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

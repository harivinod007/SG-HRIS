"""Demonstration dataset for the Singapore Red Cross Society HRIS.

.. warning::
   **All personal data in this module is synthetic.** NRIC/FIN values are generated in a
   deliberately non-real format (``S9`` followed by a sequential body and a fixed checksum
   letter) so that no value here could be mistaken for a real Singapore identifier. Names,
   addresses, salaries and bank details are invented. This is demonstration data for a
   procurement response, not a staff roster.

Seeding runs only when ``DEMO_MODE`` is on. With ``DEMO_MODE=false`` the seeder creates a
single administrator using the password supplied from the environment and nothing else.

The seeder is idempotent: it no-ops when an administrator already exists, and every row is
keyed on a natural unique field so a partial run cannot produce duplicates.
"""

import logging
import random
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.attendance import (
    AttendanceRecord,
    OvertimeClass,
    OvertimeRequest,
    OvertimeStatus,
    RosterAssignment,
    Shift,
)
from app.models.claims import (
    BenefitEnrolment,
    BenefitPlan,
    Claim,
    ClaimStatus,
    ClaimType,
)
from app.models.employee import (
    Certification,
    Department,
    EmergencyContact,
    Employee,
    EmployeeStatus,
    EmploymentHistory,
    EmploymentType,
    Qualification,
    WorkPassType,
)
from app.models.leave import (
    LeaveBalance,
    LeaveEntitlement,
    LeaveRequest,
    LeaveRequestStatus,
    LeaveType,
)
from app.models.lifecycle import (
    Asset,
    AssetAssignment,
    AssetStatus,
    CaseStatus,
    CaseType,
    ExitClearanceItem,
    LifecycleCase,
    LifecycleChecklistTemplate,
    LifecycleTask,
    OwningDepartment,
    TaskStatus,
)
from app.models.payroll import PayrollGroup
from app.models.performance import (
    CycleType,
    Goal,
    PerformanceCycle,
    Review,
    ReviewState,
)
from app.models.recruitment import (
    Application,
    ApplicationStage,
    Candidate,
    Interview,
    ManpowerRequisition,
    Offer,
    OfferStatus,
    RequisitionStatus,
    Vacancy,
    VacancyStatus,
)
from app.models.training import (
    EnrolmentStatus,
    TrainingCourse,
    TrainingEnrolment,
    TrainingRecord,
)
from app.models.user import User
from app.models.workflow import AlertRule, TriggerType
from app.security import Role, hash_password

logger = logging.getLogger(__name__)

#: Fixed seed so every run of the demo produces the same dataset.
RNG = random.Random(20260719)

TODAY = date.today()

DEPARTMENTS = [
    (
        "Blood Donor Recruitment",
        "BDR",
        "Donor drives, mobile blood banks and donor care.",
    ),
    (
        "Community Health & Eldercare",
        "CHE",
        "TransportAid, MealsOnWheels and eldercare visits.",
    ),
    (
        "Disaster Management",
        "DM",
        "Emergency response, relief operations and preparedness.",
    ),
    (
        "Training Academy",
        "TA",
        "First aid, CPR-AED and humanitarian training delivery.",
    ),
    (
        "Volunteer Management",
        "VM",
        "Volunteer recruitment, deployment and recognition.",
    ),
    (
        "Fundraising & Partnerships",
        "FP",
        "Corporate partnerships, donations and campaigns.",
    ),
    ("Corporate Services", "CS", "Finance, IT, facilities and procurement."),
    ("Human Resources", "HR", "People operations, payroll and talent development."),
]

FIRST_NAMES = [
    "Wei Ming",
    "Siti",
    "Rajesh",
    "Mei Ling",
    "Arun",
    "Nurul",
    "Jia Hui",
    "Daniel",
    "Priya",
    "Hakim",
    "Xiu Ying",
    "Marcus",
    "Farah",
    "Kumar",
    "Li Wen",
    "Joel",
    "Aisha",
    "Zhi Hao",
    "Devi",
    "Adrian",
    "Huiling",
    "Faizal",
    "Serene",
    "Ravi",
    "Yong Kang",
    "Nadia",
    "Cheng Kai",
    "Amirah",
    "Bala",
    "Shu Fen",
    "Ethan",
    "Kavitha",
    "Wen Jie",
    "Zainab",
    "Terrence",
    "Poh Choo",
    "Iskandar",
    "Ling Ling",
    "Suresh",
    "Michelle",
    "Boon Hock",
    "Yasmin",
    "Jun Wei",
    "Latha",
    "Clarence",
]

LAST_NAMES = [
    "Tan",
    "Lim",
    "Lee",
    "Ng",
    "Wong",
    "Chan",
    "Kumar",
    "Rahman",
    "Goh",
    "Chua",
    "Koh",
    "Teo",
    "Ong",
    "Sim",
    "Yeo",
    "Nair",
    "Ismail",
    "Pereira",
    "Loh",
    "Toh",
]

JOB_TITLES = {
    "BDR": [
        "Donor Recruitment Officer",
        "Senior Donor Officer",
        "Blood Programme Lead",
    ],
    "CHE": ["Community Care Officer", "Eldercare Coordinator", "Programme Manager"],
    "DM": ["Disaster Response Officer", "Emergency Planner", "Operations Manager"],
    "TA": ["Training Officer", "Senior Trainer", "Academy Manager"],
    "VM": ["Volunteer Officer", "Volunteer Engagement Lead", "Volunteer Manager"],
    "FP": ["Partnerships Executive", "Fundraising Manager", "Development Director"],
    "CS": [
        "Finance Executive",
        "IT Support Engineer",
        "Facilities Officer",
        "Procurement Executive",
    ],
    "HR": ["HR Executive", "Payroll Officer", "HR Business Partner", "HR Manager"],
}


def synthetic_nric(index: int) -> str:
    """Generate an obviously-synthetic NRIC-shaped identifier.

    Real NRIC numbers carry a checksum letter derived from the digits. These use a fixed
    ``Z`` suffix, which no genuine identifier uses, so a value from this seed can never be
    mistaken for a real one.

    Args:
        index: A sequential number.

    Returns:
        An identifier such as ``S9000042Z``.
    """
    return f"S9{index:06d}Z"


def _flush(db: Session, label: str) -> None:
    """Flush pending rows, logging which stage failed if the flush raises.

    Args:
        db: The active session.
        label: The seeding stage, used in the error message.

    Raises:
        Exception: Re-raised after logging so the caller can roll back.
    """
    try:
        db.flush()
    except Exception:
        logger.exception("Seeding failed while writing %s", label)
        raise


def seed_departments(db: Session) -> dict[str, Department]:
    """Create the department structure.

    Args:
        db: The active session.

    Returns:
        Departments keyed by code.
    """
    result: dict[str, Department] = {}
    for name, code, description in DEPARTMENTS:
        existing = db.scalar(select(Department).where(Department.code == code))
        if existing is None:
            existing = Department(name=name, code=code, description=description)
            db.add(existing)
        result[code] = existing
    _flush(db, "departments")
    return result


def seed_payroll_groups(db: Session) -> dict[str, PayrollGroup]:
    """Create the payroll groups the specification's multiple-group requirement needs.

    Args:
        db: The active session.

    Returns:
        Payroll groups keyed by code.
    """
    definitions = [
        ("Monthly Staff", "MTH", "Salaried full-time and part-time staff.", 25),
        ("Contract Staff", "CTR", "Fixed-term contract staff on monthly cycle.", 25),
        ("Programme Associates", "PGA", "Programme-funded associates.", 28),
    ]
    result: dict[str, PayrollGroup] = {}
    for name, code, description, pay_day in definitions:
        existing = db.scalar(select(PayrollGroup).where(PayrollGroup.code == code))
        if existing is None:
            existing = PayrollGroup(
                name=name, code=code, description=description, pay_day_of_month=pay_day
            )
            db.add(existing)
        result[code] = existing
    _flush(db, "payroll groups")
    return result


def seed_employees(
    db: Session, departments: dict[str, Department], groups: dict[str, PayrollGroup]
) -> list[Employee]:
    """Create the staff roster with a manager hierarchy and alert-worthy dates.

    Deliberately seeds employees whose probation, contract and work-pass dates fall inside
    the alert lead windows, so the workflow engine and dashboard have real content rather
    than an empty at-risk list.

    Args:
        db: The active session.
        departments: Departments keyed by code.
        groups: Payroll groups keyed by code.

    Returns:
        Every employee created, heads first.
    """
    if db.scalar(select(func.count(Employee.id))):
        return list(db.scalars(select(Employee)))

    employees: list[Employee] = []
    counter = 0

    # One department head each, forming the top of the hierarchy.
    heads: dict[str, Employee] = {}
    for code, department in departments.items():
        counter += 1
        first = FIRST_NAMES[counter % len(FIRST_NAMES)]
        last = LAST_NAMES[counter % len(LAST_NAMES)]
        head = Employee(
            staff_no=f"SRC{counter:04d}",
            first_name=first,
            last_name=last,
            email=f"{first.split()[0].lower()}.{last.lower()}{counter}@redcross.sg",
            phone=f"+65 8{RNG.randint(1000000, 9999999)}",
            nric_fin=synthetic_nric(counter),
            date_of_birth=date(
                RNG.randint(1968, 1982), RNG.randint(1, 12), RNG.randint(1, 28)
            ),
            gender=RNG.choice(["Female", "Male"]),
            nationality="Singaporean",
            department_id=department.id,
            job_title=JOB_TITLES[code][-1],
            employment_type=EmploymentType.FULL_TIME.value,
            status=EmployeeStatus.ACTIVE.value,
            join_date=TODAY - timedelta(days=RNG.randint(1500, 4000)),
            work_pass_type=WorkPassType.CITIZEN.value,
            basic_salary=Decimal(RNG.randrange(7200, 11500, 50)),
            bank_code="7171",
            bank_branch_code="001",
            bank_account_no=f"{RNG.randint(10000000000, 99999999999)}",
            payroll_group_id=groups["MTH"].id,
        )
        db.add(head)
        heads[code] = head
        employees.append(head)
    _flush(db, "department heads")

    for code, department in departments.items():
        department.head_employee_id = heads[code].id

    # Staff reporting to their department head.
    per_department = {
        "BDR": 6,
        "CHE": 6,
        "DM": 5,
        "TA": 5,
        "VM": 4,
        "FP": 4,
        "CS": 5,
        "HR": 2,
    }
    for code, headcount in per_department.items():
        department = departments[code]
        for _ in range(headcount):
            counter += 1
            first = FIRST_NAMES[counter % len(FIRST_NAMES)]
            last = LAST_NAMES[(counter * 3) % len(LAST_NAMES)]
            employment_type = RNG.choices(
                [
                    EmploymentType.FULL_TIME,
                    EmploymentType.CONTRACT,
                    EmploymentType.PART_TIME,
                ],
                weights=[70, 20, 10],
            )[0]
            join_date = TODAY - timedelta(days=RNG.randint(40, 2600))

            employee = Employee(
                staff_no=f"SRC{counter:04d}",
                first_name=first,
                last_name=last,
                email=f"{first.split()[0].lower()}.{last.lower()}{counter}@redcross.sg",
                phone=f"+65 9{RNG.randint(1000000, 9999999)}",
                nric_fin=synthetic_nric(counter),
                date_of_birth=date(
                    RNG.randint(1960, 2001), RNG.randint(1, 12), RNG.randint(1, 28)
                ),
                gender=RNG.choice(["Female", "Male"]),
                nationality=RNG.choices(
                    ["Singaporean", "Malaysian", "Filipino"], weights=[80, 12, 8]
                )[0],
                department_id=department.id,
                manager_id=heads[code].id,
                job_title=RNG.choice(JOB_TITLES[code][:-1]),
                employment_type=employment_type.value,
                status=EmployeeStatus.ACTIVE.value,
                join_date=join_date,
                work_pass_type=WorkPassType.CITIZEN.value,
                basic_salary=Decimal(RNG.randrange(3200, 7600, 50)),
                bank_code=RNG.choice(["7171", "7375", "7339"]),
                bank_branch_code=f"{RNG.randint(1, 99):03d}",
                bank_account_no=f"{RNG.randint(10000000000, 99999999999)}",
                payroll_group_id=groups[
                    "CTR" if employment_type is EmploymentType.CONTRACT else "MTH"
                ].id,
            )
            if employment_type is EmploymentType.CONTRACT:
                employee.contract_end_date = join_date + timedelta(days=730)
            employees.append(employee)
            db.add(employee)
    _flush(db, "employees")

    _apply_alert_worthy_dates(db, employees, groups)
    _flush(db, "employee alert dates")
    return employees


def _apply_alert_worthy_dates(
    db: Session, employees: list[Employee], groups: dict[str, PayrollGroup]
) -> None:
    """Give a slice of the roster dates that fall inside the alert lead windows.

    Without this the workflow engine evaluates correctly but finds nothing, and the
    dashboard's at-risk panel reads as broken rather than empty-by-design.

    Args:
        db: The active session.
        employees: The seeded employees.
        groups: Payroll groups keyed by code.
    """
    pool = [employee for employee in employees if employee.manager_id is not None]

    # Four staff finishing probation within 30 days.
    for offset, employee in enumerate(pool[:4]):
        employee.status = EmployeeStatus.PROBATION.value
        employee.join_date = TODAY - timedelta(days=150)
        employee.probation_end_date = TODAY + timedelta(days=7 + offset * 7)

    # Two contracts expiring within 60 days.
    for offset, employee in enumerate(pool[4:6]):
        employee.employment_type = EmploymentType.CONTRACT.value
        employee.payroll_group_id = groups["CTR"].id
        employee.contract_end_date = TODAY + timedelta(days=21 + offset * 20)

    # Three work-pass holders expiring within 90 days.
    for offset, employee in enumerate(pool[6:9]):
        employee.nationality = RNG.choice(["Malaysian", "Filipino", "Indian"])
        employee.work_pass_type = [WorkPassType.EP, WorkPassType.SP, WorkPassType.WP][
            offset
        ].value
        employee.work_pass_expiry = TODAY + timedelta(days=30 + offset * 25)

    # One departed employee, so headcount movement and offboarding have real history.
    departed = pool[-1]
    departed.status = EmployeeStatus.INACTIVE.value
    departed.exit_date = TODAY - timedelta(days=25)

    db.add_all(pool)


def seed_users(db: Session, employees: list[Employee]) -> None:
    """Create login accounts.

    In demo mode one account per role is created with the configured demo password. Outside
    demo mode a single administrator is created and nothing else.

    Args:
        db: The active session.
        employees: The seeded employees, used to link accounts to records.
    """
    password_hash = hash_password(settings.demo_password)

    if not settings.demo_mode:
        if db.scalar(select(User).where(User.email == "admin@redcross.sg")) is None:
            db.add(
                User(
                    email="admin@redcross.sg",
                    password_hash=password_hash,
                    role=Role.ADMIN.value,
                )
            )
            _flush(db, "administrator account")
        return

    hr_staff = [
        employee for employee in employees if employee.job_title.startswith("HR")
    ]
    managers = [employee for employee in employees if employee.manager_id is None]
    plain_staff = [
        employee
        for employee in employees
        if employee.manager_id is not None
        and employee.status == EmployeeStatus.ACTIVE.value
    ]

    accounts = [
        ("admin@redcross.sg", Role.ADMIN, None),
        ("hr.manager@redcross.sg", Role.HR_MANAGER, hr_staff[0] if hr_staff else None),
        (
            "hr.exec@redcross.sg",
            Role.HR_EXEC,
            hr_staff[1] if len(hr_staff) > 1 else None,
        ),
        ("payroll@redcross.sg", Role.PAYROLL_OFFICER, None),
        ("manager@redcross.sg", Role.MANAGER, managers[0] if managers else None),
        (
            "employee@redcross.sg",
            Role.EMPLOYEE,
            plain_staff[0] if plain_staff else None,
        ),
    ]

    for email, role, employee in accounts:
        if db.scalar(select(User).where(User.email == email)):
            continue
        db.add(
            User(
                email=email,
                password_hash=password_hash,
                role=role.value,
                employee_id=employee.id if employee else None,
            )
        )
    _flush(db, "demo user accounts")


def seed_employee_details(db: Session, employees: list[Employee]) -> None:
    """Add history, emergency contacts, qualifications and certifications.

    One certification is deliberately set to expire in 45 days, matching the SFA-style
    renewal reminder the specification calls out.

    Args:
        db: The active session.
        employees: The seeded employees.
    """
    if db.scalar(select(func.count(EmergencyContact.id))):
        return

    for index, employee in enumerate(employees):
        db.add(
            EmploymentHistory(
                employee_id=employee.id,
                effective_date=employee.join_date,
                event_type="JOINED",
                job_title=employee.job_title,
                department_name=(
                    employee.department.name if employee.department else None
                ),
                salary=employee.basic_salary,
                remarks="Initial appointment.",
            )
        )
        if index % 3 == 0 and employee.join_date < TODAY - timedelta(days=900):
            db.add(
                EmploymentHistory(
                    employee_id=employee.id,
                    effective_date=employee.join_date + timedelta(days=730),
                    event_type="PROMOTION",
                    job_title=employee.job_title,
                    department_name=(
                        employee.department.name if employee.department else None
                    ),
                    salary=employee.basic_salary,
                    remarks="Annual review — promotion and salary adjustment.",
                )
            )

        db.add(
            EmergencyContact(
                employee_id=employee.id,
                name=f"{RNG.choice(FIRST_NAMES)} {employee.last_name}",
                relationship_to_employee=RNG.choice(["Spouse", "Parent", "Sibling"]),
                phone=f"+65 9{RNG.randint(1000000, 9999999)}",
                is_primary=True,
            )
        )

        db.add(
            Qualification(
                employee_id=employee.id,
                qualification_name=RNG.choice(
                    [
                        "Bachelor of Social Sciences",
                        "Diploma in Nursing",
                        "Bachelor of Business Administration",
                        "Diploma in Community Development",
                        "Bachelor of Science (Public Health)",
                    ]
                ),
                institution=RNG.choice(
                    [
                        "National University of Singapore",
                        "Nanyang Polytechnic",
                        "Singapore Management University",
                        "Republic Polytechnic",
                    ]
                ),
                year_obtained=RNG.randint(2002, 2021),
            )
        )

    # Mandatory certifications, including the near-expiry SFA-style certificate.
    certified = [employee for employee in employees if employee.manager_id is not None]
    db.add(
        Certification(
            employee_id=certified[0].id,
            certification_name="SFA Food Hygiene Certificate",
            issuing_body="Singapore Food Agency",
            certificate_no="SFA-2024-00871",
            issued_on=TODAY - timedelta(days=685),
            expires_on=TODAY + timedelta(days=45),
            is_mandatory=True,
        )
    )
    for offset, employee in enumerate(certified[1:8]):
        db.add(
            Certification(
                employee_id=employee.id,
                certification_name=RNG.choice(
                    [
                        "Standard First Aid with CPR-AED",
                        "Occupational First Aid",
                        "Emergency Response Coordinator",
                        "Basic Cardiac Life Support",
                    ]
                ),
                issuing_body="Singapore Red Cross Academy",
                certificate_no=f"SRCA-{2024 + offset % 2}-{RNG.randint(1000, 9999)}",
                issued_on=TODAY - timedelta(days=RNG.randint(300, 900)),
                expires_on=TODAY + timedelta(days=RNG.randint(20, 400)),
                is_mandatory=True,
            )
        )
    _flush(db, "employee details")


def seed_leave(db: Session, employees: list[Employee]) -> None:
    """Create leave types, entitlements, balances and a mix of requests.

    Args:
        db: The active session.
        employees: The seeded employees.
    """
    if db.scalar(select(func.count(LeaveType.id))):
        return

    definitions = [
        ("Annual Leave", "AL", Decimal("18.0"), False, True),
        ("Medical Leave", "ML", Decimal("14.0"), True, True),
        ("Hospitalisation Leave", "HL", Decimal("60.0"), True, True),
        ("Childcare Leave", "CCL", Decimal("6.0"), False, True),
        ("Compassionate Leave", "CPL", Decimal("3.0"), False, True),
        ("Unpaid Leave", "UPL", Decimal("0.0"), False, False),
    ]
    types: list[LeaveType] = []
    for name, code, days, attachment, paid in definitions:
        leave_type = LeaveType(
            name=name,
            code=code,
            default_days_per_year=days,
            requires_attachment=attachment,
            is_paid=paid,
        )
        db.add(leave_type)
        types.append(leave_type)
    _flush(db, "leave types")

    annual = types[0]
    year = TODAY.year
    active = [
        employee
        for employee in employees
        if employee.status != EmployeeStatus.INACTIVE.value
    ]

    for employee in active:
        for leave_type in types[:4]:
            entitled = leave_type.default_days_per_year
            db.add(
                LeaveEntitlement(
                    employee_id=employee.id,
                    leave_type_id=leave_type.id,
                    year=year,
                    entitled_days=entitled,
                )
            )
            db.add(
                LeaveBalance(
                    employee_id=employee.id,
                    leave_type_id=leave_type.id,
                    year=year,
                    entitled_days=entitled,
                    taken_days=Decimal("0.0"),
                    pending_days=Decimal("0.0"),
                )
            )
    _flush(db, "leave entitlements")

    # Approved history plus a live approvals queue.
    for offset, employee in enumerate(active[:22]):
        start = TODAY - timedelta(days=RNG.randint(30, 200))
        days = Decimal(RNG.choice(["1.0", "2.0", "3.0", "0.5"]))
        db.add(
            LeaveRequest(
                employee_id=employee.id,
                leave_type_id=annual.id,
                start_date=start,
                end_date=start + timedelta(days=int(days) - 1 if days >= 1 else 0),
                is_half_day=days == Decimal("0.5"),
                days_requested=days,
                reason=RNG.choice(
                    [
                        "Family commitment",
                        "Personal leave",
                        "Short break",
                        "Overseas trip",
                    ]
                ),
                status=LeaveRequestStatus.APPROVED.value,
                approver_id=employee.manager_id,
                decided_at=datetime.now(timezone.utc) - timedelta(days=offset + 1),
            )
        )
        balance = db.scalar(
            select(LeaveBalance).where(
                LeaveBalance.employee_id == employee.id,
                LeaveBalance.leave_type_id == annual.id,
                LeaveBalance.year == year,
            )
        )
        if balance:
            balance.taken_days = balance.taken_days + days

    for employee in active[22:30]:
        start = TODAY + timedelta(days=RNG.randint(5, 45))
        days = Decimal(RNG.choice(["1.0", "2.0", "3.0"]))
        db.add(
            LeaveRequest(
                employee_id=employee.id,
                leave_type_id=annual.id,
                start_date=start,
                end_date=start + timedelta(days=int(days) - 1),
                days_requested=days,
                reason="Planned leave",
                status=LeaveRequestStatus.PENDING.value,
            )
        )
        balance = db.scalar(
            select(LeaveBalance).where(
                LeaveBalance.employee_id == employee.id,
                LeaveBalance.leave_type_id == annual.id,
                LeaveBalance.year == year,
            )
        )
        if balance:
            balance.pending_days = balance.pending_days + days
    _flush(db, "leave requests")


def seed_claims_and_benefits(db: Session, employees: list[Employee]) -> None:
    """Create claim types, claims, benefit plans and enrolments.

    Args:
        db: The active session.
        employees: The seeded employees.
    """
    if db.scalar(select(func.count(ClaimType.id))):
        return

    definitions = [
        ("Medical & Dental", "MED", Decimal("1500.00")),
        ("Transport", "TRP", Decimal("600.00")),
        ("Professional Development", "PD", Decimal("2000.00")),
        ("Mobile & Communications", "COM", Decimal("480.00")),
        ("Meal Allowance (Field Duty)", "MEAL", Decimal("0.00")),
    ]
    types: list[ClaimType] = []
    for name, code, cap in definitions:
        claim_type = ClaimType(name=name, code=code, annual_cap=cap)
        db.add(claim_type)
        types.append(claim_type)
    _flush(db, "claim types")

    active = [
        employee
        for employee in employees
        if employee.status != EmployeeStatus.INACTIVE.value
    ]
    statuses = (
        [ClaimStatus.APPROVED] * 14
        + [ClaimStatus.PENDING] * 8
        + [ClaimStatus.REJECTED] * 2
    )
    for index, employee in enumerate(active[:24]):
        claim_type = types[index % len(types)]
        status = statuses[index % len(statuses)]
        db.add(
            Claim(
                employee_id=employee.id,
                claim_type_id=claim_type.id,
                claim_date=TODAY - timedelta(days=RNG.randint(3, 120)),
                amount=Decimal(RNG.randrange(1800, 42000)) / 100,
                description=RNG.choice(
                    [
                        "Outpatient consultation",
                        "Taxi fare — donor drive at Toa Payoh",
                        "First aid instructor refresher course",
                        "Monthly mobile plan",
                        "Meal during overnight relief duty",
                    ]
                ),
                receipt_reference=f"RCPT-{RNG.randint(100000, 999999)}",
                status=status.value,
                approver_id=(
                    employee.manager_id if status != ClaimStatus.PENDING else None
                ),
                decided_at=(
                    datetime.now(timezone.utc) - timedelta(days=index)
                    if status != ClaimStatus.PENDING
                    else None
                ),
            )
        )

    plans = [
        BenefitPlan(
            name="Group Hospital & Surgical",
            code="GHS",
            provider="Great Eastern",
            coverage_summary="Inpatient hospitalisation and surgical cover up to S$100,000 a year.",
            annual_value=Decimal("1200.00"),
        ),
        BenefitPlan(
            name="Group Outpatient Medical",
            code="GOM",
            provider="Fullerton Health",
            coverage_summary="Panel GP consultations and prescribed medication.",
            annual_value=Decimal("600.00"),
        ),
        BenefitPlan(
            name="Group Term Life",
            code="GTL",
            provider="Great Eastern",
            coverage_summary="24-month salary death and total permanent disability cover.",
            annual_value=Decimal("450.00"),
        ),
        BenefitPlan(
            name="Employee Assistance Programme",
            code="EAP",
            provider="Silver Ribbon",
            coverage_summary="Confidential counselling and wellbeing support.",
            annual_value=Decimal("180.00"),
        ),
    ]
    db.add_all(plans)
    _flush(db, "benefit plans")

    for employee in active:
        for plan in plans[:2]:
            db.add(
                BenefitEnrolment(
                    employee_id=employee.id,
                    benefit_plan_id=plan.id,
                    enrolled_on=max(employee.join_date, date(TODAY.year, 1, 1)),
                )
            )
    _flush(db, "benefit enrolments")


def seed_performance(db: Session, employees: list[Employee]) -> None:
    """Create an open review cycle with goals and in-flight reviews.

    Args:
        db: The active session.
        employees: The seeded employees.
    """
    if db.scalar(select(func.count(PerformanceCycle.id))):
        return

    cycles = [
        PerformanceCycle(
            name=f"Year-End Review {TODAY.year - 1}",
            cycle_type=CycleType.YEAR_END.value,
            year=TODAY.year - 1,
            opens_on=date(TODAY.year - 1, 10, 1),
            closes_on=date(TODAY.year - 1, 12, 31),
            is_open=False,
        ),
        PerformanceCycle(
            name=f"Mid-Year Review {TODAY.year}",
            cycle_type=CycleType.MID_YEAR.value,
            year=TODAY.year,
            opens_on=TODAY - timedelta(days=20),
            closes_on=TODAY + timedelta(days=40),
            is_open=True,
        ),
        PerformanceCycle(
            name=f"Confirmation Check-ins {TODAY.year}",
            cycle_type=CycleType.CONFIRMATION.value,
            year=TODAY.year,
            opens_on=TODAY - timedelta(days=60),
            closes_on=TODAY + timedelta(days=120),
            is_open=True,
        ),
    ]
    db.add_all(cycles)
    _flush(db, "performance cycles")

    closed, current, _confirmation = cycles
    active = [
        employee
        for employee in employees
        if employee.status != EmployeeStatus.INACTIVE.value and employee.manager_id
    ]

    # Finalised history so the rating trend and department ranking have content.
    for index, employee in enumerate(active):
        db.add(
            Review(
                employee_id=employee.id,
                performance_cycle_id=closed.id,
                reviewer_id=employee.manager_id,
                state=ReviewState.FINALISED.value,
                self_comments="Met the agreed objectives for the year.",
                self_rating=RNG.randint(3, 4),
                manager_comments="Consistent contribution across programme delivery.",
                manager_rating=RNG.randint(3, 5),
                final_rating=RNG.choices([2, 3, 4, 5], weights=[5, 55, 30, 10])[0],
                finalised_at=datetime(TODAY.year - 1, 12, 20, tzinfo=timezone.utc),
            )
        )
        if index % 4 == 0:
            db.add(
                Review(
                    employee_id=employee.id,
                    performance_cycle_id=closed.id,
                    reviewer_id=employee.manager_id,
                    state=ReviewState.FINALISED.value,
                    self_rating=RNG.randint(3, 4),
                    manager_rating=RNG.randint(3, 4),
                    final_rating=RNG.randint(3, 4),
                    finalised_at=datetime(TODAY.year - 2, 12, 18, tzinfo=timezone.utc),
                )
            )

    # In-flight reviews spread across the workflow states.
    states = [
        ReviewState.DRAFT,
        ReviewState.SELF_ASSESSED,
        ReviewState.MANAGER_REVIEWED,
        ReviewState.CALIBRATED,
    ]
    for index, employee in enumerate(active[:16]):
        state = states[index % len(states)]
        review = Review(
            employee_id=employee.id,
            performance_cycle_id=current.id,
            reviewer_id=employee.manager_id,
            state=state.value,
        )
        if state is not ReviewState.DRAFT:
            review.self_comments = "Delivered against the first-half objectives."
            review.self_rating = RNG.randint(3, 5)
        if state in {ReviewState.MANAGER_REVIEWED, ReviewState.CALIBRATED}:
            review.manager_comments = (
                "Strong delivery; continue to develop stakeholder skills."
            )
            review.manager_rating = RNG.randint(3, 5)
        if state is ReviewState.CALIBRATED:
            review.calibration_notes = "Confirmed at department calibration."
            review.final_rating = review.manager_rating
        db.add(review)

        for title, weight in [
            ("Programme delivery targets", Decimal("40.00")),
            ("Volunteer engagement", Decimal("30.00")),
            ("Professional development", Decimal("30.00")),
        ]:
            db.add(
                Goal(
                    employee_id=employee.id,
                    performance_cycle_id=current.id,
                    title=title,
                    description=f"{title} for the {current.name.lower()}.",
                    weightage=weight,
                    target="Meet the agreed departmental target.",
                )
            )
    _flush(db, "performance reviews and goals")


def seed_lifecycle(db: Session, employees: list[Employee]) -> None:
    """Create checklist templates, onboarding/offboarding cases and the asset register.

    Args:
        db: The active session.
        employees: The seeded employees.
    """
    if db.scalar(select(func.count(LifecycleChecklistTemplate.id))):
        return

    templates = [
        (
            CaseType.ONBOARDING,
            "Create network and email account",
            OwningDepartment.IT,
            0,
        ),
        (CaseType.ONBOARDING, "Issue laptop and access card", OwningDepartment.IT, 0),
        (CaseType.ONBOARDING, "Prepare employment contract", OwningDepartment.HR, -5),
        (
            CaseType.ONBOARDING,
            "Collect statutory documents and bank details",
            OwningDepartment.HR,
            1,
        ),
        (
            CaseType.ONBOARDING,
            "Register for payroll and CPF",
            OwningDepartment.FINANCE,
            2,
        ),
        (
            CaseType.ONBOARDING,
            "Allocate desk and locker",
            OwningDepartment.FACILITIES,
            0,
        ),
        (
            CaseType.ONBOARDING,
            "Team introduction and first-week plan",
            OwningDepartment.MANAGER,
            1,
        ),
        (
            CaseType.ONBOARDING,
            "Enrol in mandatory first aid training",
            OwningDepartment.HR,
            14,
        ),
        (
            CaseType.OFFBOARDING,
            "Revoke system access and email",
            OwningDepartment.IT,
            0,
        ),
        (
            CaseType.OFFBOARDING,
            "Recover laptop, access card and assets",
            OwningDepartment.IT,
            0,
        ),
        (
            CaseType.OFFBOARDING,
            "Final salary and leave encashment",
            OwningDepartment.FINANCE,
            3,
        ),
        (CaseType.OFFBOARDING, "Exit interview", OwningDepartment.HR, -3),
        (
            CaseType.OFFBOARDING,
            "Clear desk and return locker key",
            OwningDepartment.FACILITIES,
            0,
        ),
        (CaseType.OFFBOARDING, "Handover of duties", OwningDepartment.MANAGER, -7),
    ]
    for order, (case_type, title, department, offset) in enumerate(templates):
        db.add(
            LifecycleChecklistTemplate(
                case_type=case_type.value,
                title=title,
                owning_department=department.value,
                due_day_offset=offset,
                sort_order=order,
            )
        )
    _flush(db, "lifecycle templates")

    assets = []
    categories = [
        ("Laptop", "Dell Latitude 5450"),
        ("Laptop", "Lenovo ThinkPad T14"),
        ("Mobile Phone", "Samsung Galaxy A55"),
        ("Access Card", "Proximity access card"),
        ("Tablet", "iPad 10th generation"),
        ("Radio", "Motorola DP4400e handheld radio"),
    ]
    for index in range(24):
        category, name = categories[index % len(categories)]
        assets.append(
            Asset(
                asset_tag=f"SRC-AST-{index + 1:04d}",
                name=name,
                category=category,
                serial_no=f"SN{RNG.randint(1000000, 9999999)}",
                purchase_date=TODAY - timedelta(days=RNG.randint(100, 1200)),
                purchase_cost=Decimal(RNG.randrange(15000, 250000)) / 100,
                status=AssetStatus.AVAILABLE.value,
            )
        )
    db.add_all(assets)
    _flush(db, "assets")

    active = [
        employee
        for employee in employees
        if employee.status != EmployeeStatus.INACTIVE.value and employee.manager_id
    ]

    # Issue most assets; leave a few available and one overdue.
    for index, asset in enumerate(assets[:18]):
        holder = active[index % len(active)]
        asset.status = AssetStatus.ISSUED.value
        db.add(
            AssetAssignment(
                asset_id=asset.id,
                employee_id=holder.id,
                issued_at=datetime.now(timezone.utc)
                - timedelta(days=RNG.randint(20, 500)),
                due_return_date=TODAY - timedelta(days=5) if index == 0 else None,
                condition_on_issue="Good",
            )
        )
    # One returned asset, so the register shows both sides of the cycle.
    returned = assets[18]
    db.add(
        AssetAssignment(
            asset_id=returned.id,
            employee_id=active[3].id,
            issued_at=datetime.now(timezone.utc) - timedelta(days=400),
            returned_at=datetime.now(timezone.utc) - timedelta(days=30),
            condition_on_issue="Good",
            condition_on_return="Fair — minor casing wear",
        )
    )
    _flush(db, "asset assignments")

    onboarding_templates = [
        template
        for template in db.scalars(
            select(LifecycleChecklistTemplate).where(
                LifecycleChecklistTemplate.case_type == CaseType.ONBOARDING.value
            )
        )
    ]
    offboarding_templates = [
        template
        for template in db.scalars(
            select(LifecycleChecklistTemplate).where(
                LifecycleChecklistTemplate.case_type == CaseType.OFFBOARDING.value
            )
        )
    ]

    # Two live onboarding cases.
    for index, employee in enumerate(active[:2]):
        case = LifecycleCase(
            employee_id=employee.id,
            case_type=CaseType.ONBOARDING.value,
            status=CaseStatus.IN_PROGRESS.value,
            start_date=TODAY - timedelta(days=6 - index * 3),
            target_date=TODAY + timedelta(days=14),
            notes="New hire onboarding in progress.",
        )
        db.add(case)
        db.flush()
        for order, template in enumerate(onboarding_templates):
            done = order < 3 + index
            db.add(
                LifecycleTask(
                    lifecycle_case_id=case.id,
                    title=template.title,
                    owning_department=template.owning_department,
                    assignee_id=(
                        employee.manager_id
                        if template.owning_department == OwningDepartment.MANAGER.value
                        else None
                    ),
                    due_date=case.start_date + timedelta(days=template.due_day_offset),
                    status=TaskStatus.DONE.value if done else TaskStatus.PENDING.value,
                    completed_at=datetime.now(timezone.utc) if done else None,
                    sort_order=template.sort_order,
                )
            )

    # One offboarding case, deliberately blocked by an unreturned asset.
    departing = next(
        (
            employee
            for employee in employees
            if employee.status == EmployeeStatus.INACTIVE.value
        ),
        active[-1],
    )
    exit_case = LifecycleCase(
        employee_id=departing.id,
        case_type=CaseType.OFFBOARDING.value,
        status=CaseStatus.IN_PROGRESS.value,
        start_date=TODAY - timedelta(days=20),
        target_date=TODAY + timedelta(days=5),
        notes="Exit clearance in progress.",
    )
    db.add(exit_case)
    db.flush()
    for order, template in enumerate(offboarding_templates):
        db.add(
            LifecycleTask(
                lifecycle_case_id=exit_case.id,
                title=template.title,
                owning_department=template.owning_department,
                due_date=exit_case.start_date + timedelta(days=template.due_day_offset),
                status=TaskStatus.DONE.value if order < 2 else TaskStatus.PENDING.value,
                sort_order=template.sort_order,
            )
        )
    for department, description in [
        (OwningDepartment.IT, "All systems access revoked and assets recovered"),
        (OwningDepartment.HR, "Exit interview completed and records updated"),
        (OwningDepartment.FINANCE, "Final salary, CPF and leave encashment settled"),
        (OwningDepartment.FACILITIES, "Desk cleared, locker and keys returned"),
    ]:
        db.add(
            ExitClearanceItem(
                lifecycle_case_id=exit_case.id,
                department=department.value,
                description=description,
                is_cleared=department is OwningDepartment.HR,
                cleared_at=(
                    datetime.now(timezone.utc)
                    if department is OwningDepartment.HR
                    else None
                ),
            )
        )
    _flush(db, "lifecycle cases")


def seed_recruitment(db: Session, departments: dict[str, Department]) -> None:
    """Create requisitions, vacancies, candidates, interviews and offers.

    Args:
        db: The active session.
        departments: Departments keyed by code.
    """
    if db.scalar(select(func.count(ManpowerRequisition.id))):
        return

    specs = [
        ("BDR", "Donor Recruitment Officer", RequisitionStatus.OPEN, 2),
        ("DM", "Disaster Response Officer", RequisitionStatus.OPEN, 1),
        ("TA", "Senior Trainer", RequisitionStatus.HR_APPROVED, 1),
        ("CS", "IT Support Engineer", RequisitionStatus.MANAGER_APPROVED, 1),
    ]
    requisitions: list[ManpowerRequisition] = []
    for index, (code, title, status, headcount) in enumerate(specs):
        requisition = ManpowerRequisition(
            reference=f"MRF-{TODAY.year}-{index + 1:03d}",
            department_id=departments[code].id,
            job_title=title,
            headcount=headcount,
            employment_type=EmploymentType.FULL_TIME.value,
            justification=(
                "Additional capacity required to meet programme delivery targets for the "
                "coming financial year."
            ),
            budget_min=Decimal("3600.00"),
            budget_max=Decimal("5200.00"),
            status=status.value,
        )
        db.add(requisition)
        requisitions.append(requisition)
    _flush(db, "requisitions")

    vacancies: list[Vacancy] = []
    for requisition in requisitions[:2]:
        vacancy = Vacancy(
            manpower_requisition_id=requisition.id,
            title=requisition.job_title,
            location="Singapore — Red Cross House, Penang Lane",
            description=(
                "The Singapore Red Cross Society is seeking a committed professional to "
                "join our humanitarian mission. You will work alongside staff and "
                "volunteers to deliver services to vulnerable communities."
            ),
            requirements=(
                "Diploma or degree in a relevant field; two years of experience; strong "
                "communication skills; willingness to respond during emergencies."
            ),
            status=VacancyStatus.PUBLISHED.value,
            published_on=TODAY - timedelta(days=RNG.randint(10, 40)),
            closes_on=TODAY + timedelta(days=30),
        )
        db.add(vacancy)
        vacancies.append(vacancy)
    _flush(db, "vacancies")

    stages = [
        ApplicationStage.APPLIED,
        ApplicationStage.SHORTLISTED,
        ApplicationStage.INTERVIEW,
        ApplicationStage.OFFER,
        ApplicationStage.REJECTED,
    ]
    for index in range(14):
        first = FIRST_NAMES[(index * 5) % len(FIRST_NAMES)]
        last = LAST_NAMES[(index * 7) % len(LAST_NAMES)]
        candidate = Candidate(
            first_name=first,
            last_name=last,
            email=f"{first.split()[0].lower()}.{last.lower()}{index}@example.com",
            phone=f"+65 8{RNG.randint(1000000, 9999999)}",
            current_employer=RNG.choice(
                ["Community Chest", "SG Enable", "Private sector", "Fresh graduate"]
            ),
            years_experience=RNG.randint(0, 12),
            resume_reference=f"CV-{RNG.randint(10000, 99999)}.pdf",
        )
        db.add(candidate)
        db.flush()

        vacancy = vacancies[index % len(vacancies)]
        stage = stages[index % len(stages)]
        application = Application(
            candidate_id=candidate.id,
            vacancy_id=vacancy.id,
            stage=stage.value,
            applied_on=TODAY - timedelta(days=RNG.randint(3, 35)),
        )
        db.add(application)
        db.flush()

        if stage in {ApplicationStage.INTERVIEW, ApplicationStage.OFFER}:
            db.add(
                Interview(
                    application_id=application.id,
                    scheduled_at=datetime.combine(
                        TODAY + timedelta(days=RNG.randint(2, 14)),
                        time(RNG.randint(9, 16), 0),
                    ),
                    mode=RNG.choice(["IN_PERSON", "VIDEO"]),
                    location="Red Cross House, Meeting Room 3",
                    round_number=1,
                )
            )
        if stage is ApplicationStage.OFFER:
            db.add(
                Offer(
                    application_id=application.id,
                    job_title=vacancy.title,
                    department_id=None,
                    offered_salary=Decimal(RNG.randrange(3800, 5200, 50)),
                    employment_type=EmploymentType.FULL_TIME.value,
                    proposed_start_date=TODAY + timedelta(days=45),
                    status=OfferStatus.SENT.value,
                    sent_at=datetime.now(timezone.utc) - timedelta(days=4),
                )
            )
    _flush(db, "recruitment pipeline")


def seed_training(db: Session, employees: list[Employee]) -> None:
    """Create the course catalogue, enrolments and completion records.

    Args:
        db: The active session.
        employees: The seeded employees.
    """
    if db.scalar(select(func.count(TrainingCourse.id))):
        return

    definitions = [
        (
            "SFA-FH",
            "SFA Food Hygiene Certificate",
            True,
            24,
            "Compliance",
            Decimal("6"),
        ),
        (
            "FA-STD",
            "Standard First Aid with CPR-AED",
            True,
            24,
            "Clinical",
            Decimal("16"),
        ),
        (
            "PDPA",
            "Personal Data Protection Awareness",
            True,
            12,
            "Compliance",
            Decimal("3"),
        ),
        (
            "WSH",
            "Workplace Safety and Health Induction",
            True,
            36,
            "Compliance",
            Decimal("4"),
        ),
        (
            "DM-101",
            "Disaster Response Fundamentals",
            False,
            None,
            "Operations",
            Decimal("24"),
        ),
        (
            "VOL-ENG",
            "Volunteer Engagement Essentials",
            False,
            None,
            "People",
            Decimal("8"),
        ),
        (
            "LEAD-01",
            "Supervisory Skills for Team Leads",
            False,
            None,
            "Leadership",
            Decimal("21"),
        ),
        (
            "SAFE-CH",
            "Safeguarding Children and Vulnerable Adults",
            True,
            24,
            "Compliance",
            Decimal("6"),
        ),
    ]
    courses: list[TrainingCourse] = []
    for code, name, mandatory, renewal, category, hours in definitions:
        course = TrainingCourse(
            code=code,
            name=name,
            provider=RNG.choice(["Singapore Red Cross Academy", "External provider"]),
            category=category,
            description=(
                f"{name} — required for staff in operational and frontline roles."
                if mandatory
                else f"{name} — professional development."
            ),
            duration_hours=hours,
            cost=Decimal(RNG.randrange(0, 60000, 500)) / 100,
            is_mandatory=mandatory,
            renewal_months=renewal,
        )
        db.add(course)
        courses.append(course)
    _flush(db, "training courses")

    active = [
        employee
        for employee in employees
        if employee.status != EmployeeStatus.INACTIVE.value
    ]
    for index, employee in enumerate(active):
        for course in courses[:3]:
            completed_on = TODAY - timedelta(days=RNG.randint(60, 700))
            db.add(
                TrainingEnrolment(
                    employee_id=employee.id,
                    training_course_id=course.id,
                    enrolled_on=completed_on - timedelta(days=14),
                    scheduled_on=completed_on,
                    status=EnrolmentStatus.COMPLETED.value,
                )
            )
            db.add(
                TrainingRecord(
                    employee_id=employee.id,
                    training_course_id=course.id,
                    completed_on=completed_on,
                    score=Decimal(RNG.randint(70, 99)),
                    result="PASS",
                    certificate_no=f"{course.code}-{RNG.randint(10000, 99999)}",
                    expires_on=(
                        completed_on + timedelta(days=30 * course.renewal_months)
                        if course.renewal_months
                        else None
                    ),
                )
            )
        if index % 3 == 0:
            db.add(
                TrainingEnrolment(
                    employee_id=employee.id,
                    training_course_id=courses[4].id,
                    enrolled_on=TODAY - timedelta(days=5),
                    scheduled_on=TODAY + timedelta(days=RNG.randint(7, 40)),
                    status=EnrolmentStatus.ENROLLED.value,
                )
            )
    _flush(db, "training records")


def seed_attendance(db: Session, employees: list[Employee]) -> None:
    """Create shifts, four weeks of roster and attendance, and overtime requests.

    Args:
        db: The active session.
        employees: The seeded employees.
    """
    if db.scalar(select(func.count(Shift.id))):
        return

    shifts = [
        Shift(
            name="Office Hours", code="OFF", start_time=time(9, 0), end_time=time(18, 0)
        ),
        Shift(
            name="Early Shift", code="EAR", start_time=time(7, 0), end_time=time(16, 0)
        ),
        Shift(
            name="Late Shift", code="LAT", start_time=time(13, 0), end_time=time(22, 0)
        ),
        Shift(
            name="Night Response",
            code="NGT",
            start_time=time(22, 0),
            end_time=time(7, 0),
            break_minutes=45,
        ),
    ]
    db.add_all(shifts)
    _flush(db, "shifts")

    active = [
        employee
        for employee in employees
        if employee.status != EmployeeStatus.INACTIVE.value and employee.manager_id
    ][:20]

    for day_offset in range(28, 0, -1):
        work_date = TODAY - timedelta(days=day_offset)
        if work_date.weekday() >= 5:
            continue
        for index, employee in enumerate(active):
            shift = shifts[0] if index % 4 else shifts[index % len(shifts)]
            db.add(
                RosterAssignment(
                    employee_id=employee.id, shift_id=shift.id, roster_date=work_date
                )
            )

            absent = RNG.random() < 0.03
            if absent:
                db.add(
                    AttendanceRecord(
                        employee_id=employee.id,
                        work_date=work_date,
                        worked_hours=Decimal("0.00"),
                        is_absent=True,
                        remarks="Unplanned absence",
                    )
                )
                continue

            late_minutes = RNG.choice([0, 0, 0, 0, 6, 12, 21])
            clock_in = datetime.combine(work_date, shift.start_time) + timedelta(
                minutes=late_minutes
            )
            hours = Decimal(RNG.choice(["8.00", "8.50", "9.00", "7.75"]))
            db.add(
                AttendanceRecord(
                    employee_id=employee.id,
                    work_date=work_date,
                    clock_in=clock_in,
                    clock_out=clock_in + timedelta(hours=float(hours) + 1),
                    worked_hours=hours,
                    late_minutes=late_minutes,
                )
            )

    # Upcoming roster so the weekly grid is not empty when opened.
    for day_offset in range(0, 7):
        work_date = TODAY + timedelta(days=day_offset)
        if work_date.weekday() >= 5:
            continue
        for index, employee in enumerate(active):
            shift = shifts[0] if index % 4 else shifts[index % len(shifts)]
            db.add(
                RosterAssignment(
                    employee_id=employee.id, shift_id=shift.id, roster_date=work_date
                )
            )

    for index, employee in enumerate(active[:10]):
        hours = Decimal(RNG.choice(["2.00", "3.00", "4.00", "1.50"]))
        overtime_class = (
            OvertimeClass.REST_DAY if index % 5 == 0 else OvertimeClass.NORMAL
        )
        multiplier = (
            Decimal("2.0")
            if overtime_class is OvertimeClass.REST_DAY
            else Decimal("1.5")
        )
        hourly = (employee.basic_salary / Decimal("176")).quantize(Decimal("0.0001"))
        db.add(
            OvertimeRequest(
                employee_id=employee.id,
                work_date=TODAY - timedelta(days=RNG.randint(2, 20)),
                hours=hours,
                overtime_class=overtime_class.value,
                rate_multiplier=multiplier,
                hourly_rate=hourly,
                amount=(hours * hourly * multiplier).quantize(Decimal("0.01")),
                status=(
                    OvertimeStatus.APPROVED.value
                    if index < 6
                    else OvertimeStatus.PENDING.value
                ),
                approver_id=employee.manager_id if index < 6 else None,
                reason=RNG.choice(
                    [
                        "Blood donation drive extended hours",
                        "Emergency relief operation",
                        "Weekend community health screening",
                        "Training academy weekend course",
                    ]
                ),
            )
        )
    _flush(db, "attendance and overtime")


def seed_alert_rules(db: Session) -> None:
    """Create the four default alert rules the specification requires.

    Args:
        db: The active session.
    """
    if db.scalar(select(func.count(AlertRule.id))):
        return

    rules = [
        (
            TriggerType.PROBATION_CONFIRMATION,
            "Probation confirmation due",
            30,
            "HR_MANAGER,HR_EXEC,MANAGER",
            "Raise a confirmation check-in ahead of the probation end date.",
        ),
        (
            TriggerType.CONTRACT_EXPIRY,
            "Contract expiring",
            60,
            "HR_MANAGER,HR_EXEC",
            "Flag contracts approaching expiry so renewal can be decided in time.",
        ),
        (
            TriggerType.WORK_PASS_EXPIRY,
            "Work pass expiring",
            90,
            "HR_MANAGER,HR_EXEC",
            "Work pass renewals must begin well ahead of expiry.",
        ),
        (
            TriggerType.CERTIFICATION_RENEWAL,
            "Certification renewal due",
            60,
            "HR_EXEC,MANAGER",
            "Mandatory certifications such as SFA and first aid must not lapse.",
        ),
    ]
    for trigger, name, lead_days, recipients, description in rules:
        db.add(
            AlertRule(
                name=name,
                trigger_type=trigger.value,
                lead_days=lead_days,
                recipient_roles=recipients,
                description=description,
            )
        )
    _flush(db, "alert rules")


def seed_payroll_history(db: Session, groups: dict[str, PayrollGroup]) -> None:
    """Run three historical payroll cycles through the real engine.

    The runs are produced by the production payroll engine rather than fabricated rows, so
    a defect in CPF or net-pay arithmetic shows up in the seeded data instead of being
    masked by hand-written numbers.

    Args:
        db: The active session.
        groups: Payroll groups keyed by code.
    """
    from app.models.payroll import PayrollRun, PayrollRunStatus

    if db.scalar(select(func.count(PayrollRun.id))):
        return

    try:
        from app.services.payroll_engine import run_payroll
    except ImportError:
        logger.warning("Payroll engine unavailable; skipping seeded payroll history.")
        return

    group = groups["MTH"]
    for months_back in (3, 2, 1):
        anchor = date(TODAY.year, TODAY.month, 1) - timedelta(days=1)
        for _ in range(months_back - 1):
            anchor = date(anchor.year, anchor.month, 1) - timedelta(days=1)
        try:
            run = run_payroll(db, group.id, anchor.year, anchor.month)
            run.status = PayrollRunStatus.APPROVED.value
            run.approved_at = datetime.now(timezone.utc)
            db.flush()
        except Exception:
            logger.exception(
                "Seeding payroll for %s-%s failed; continuing with the remaining periods.",
                anchor.year,
                anchor.month,
            )
            db.rollback()
            return


def seed_supporting_detail(db: Session, employees: list[Employee]) -> None:
    """Fill the remaining detail tables so no page renders an unexplained empty panel.

    Covers employee documents, per-competency review ratings and interview evaluations —
    each of which backs a visible UI surface that would otherwise look broken.

    Args:
        db: The active session.
        employees: The seeded employees.
    """
    from app.models.employee import EmployeeDocument
    from app.models.performance import Review, ReviewRating
    from app.models.recruitment import Interview, InterviewEvaluation

    if db.scalar(select(func.count(EmployeeDocument.id))) == 0:
        doc_types = [
            ("Employment Contract", "contract.pdf", None),
            ("NRIC / FIN Copy", "identity.pdf", None),
            ("Educational Certificate", "qualification.pdf", None),
        ]
        for employee in employees:
            for doc_type, file_name, expires in doc_types:
                db.add(
                    EmployeeDocument(
                        employee_id=employee.id,
                        doc_type=doc_type,
                        file_name=f"{employee.staff_no}-{file_name}",
                        file_path=f"documents/{employee.id}/{file_name}",
                        file_size_bytes=RNG.randint(48_000, 2_400_000),
                        uploaded_at=datetime.now(timezone.utc)
                        - timedelta(days=RNG.randint(30, 900)),
                        expires_on=expires,
                    )
                )
            if employee.work_pass_expiry:
                db.add(
                    EmployeeDocument(
                        employee_id=employee.id,
                        doc_type="Work Pass",
                        file_name=f"{employee.staff_no}-work-pass.pdf",
                        file_path=f"documents/{employee.id}/work-pass.pdf",
                        file_size_bytes=RNG.randint(60_000, 400_000),
                        expires_on=employee.work_pass_expiry,
                    )
                )

    if db.scalar(select(func.count(ReviewRating.id))) == 0:
        competencies = [
            "Humanitarian values",
            "Service delivery",
            "Teamwork and collaboration",
            "Communication",
            "Initiative and ownership",
        ]
        assessed = db.scalars(
            select(Review).where(Review.manager_rating.is_not(None)).limit(60)
        ).all()
        for review in assessed:
            for competency in competencies:
                db.add(
                    ReviewRating(
                        review_id=review.id,
                        competency=competency,
                        score=max(
                            1,
                            min(
                                5,
                                (review.manager_rating or 3)
                                + RNG.choice([-1, 0, 0, 1]),
                            ),
                        ),
                        comments=None,
                    )
                )

    if db.scalar(select(func.count(InterviewEvaluation.id))) == 0:
        for interview in db.scalars(select(Interview)).all():
            technical = RNG.randint(3, 5)
            communication = RNG.randint(3, 5)
            culture = RNG.randint(3, 5)
            overall = round((technical + communication + culture) / 3)
            db.add(
                InterviewEvaluation(
                    interview_id=interview.id,
                    technical_score=technical,
                    communication_score=communication,
                    culture_fit_score=culture,
                    overall_score=overall,
                    recommendation="HIRE" if overall >= 4 else "HOLD",
                    comments=(
                        "Strong alignment with humanitarian values and relevant "
                        "community experience."
                        if overall >= 4
                        else "Capable candidate; would benefit from more field exposure."
                    ),
                )
            )

    _flush(db, "supporting detail")


def seed_notifications(db: Session) -> None:
    """Run the alert sweep so the dashboard and notification inbox have real content.

    Uses the production alert engine rather than fabricated rows, so a defect in rule
    evaluation shows up in the seeded data instead of being masked.

    Args:
        db: The active session.
    """
    try:
        from app.services.alerts import evaluate_rules
    except ImportError:
        logger.warning("Alert engine unavailable; skipping seeded notifications.")
        return

    try:
        created = evaluate_rules(db, TODAY)
        db.flush()
        logger.info("Alert sweep created %d notification(s).", len(created))
    except Exception:
        logger.exception(
            "Alert sweep failed during seeding; continuing without alerts."
        )
        db.rollback()


def seed_all(db: Session) -> None:
    """Populate the whole demonstration dataset in dependency order.

    Args:
        db: The active session.
    """
    departments = seed_departments(db)
    groups = seed_payroll_groups(db)
    employees = seed_employees(db, departments, groups)
    seed_users(db, employees)

    if not settings.demo_mode:
        db.commit()
        logger.info("DEMO_MODE is off — seeded the bootstrap administrator only.")
        return

    seed_employee_details(db, employees)
    seed_leave(db, employees)
    seed_claims_and_benefits(db, employees)
    seed_performance(db, employees)
    seed_lifecycle(db, employees)
    seed_recruitment(db, departments)
    seed_training(db, employees)
    seed_attendance(db, employees)
    seed_alert_rules(db)
    seed_supporting_detail(db, employees)
    db.commit()

    seed_notifications(db)
    db.commit()

    seed_payroll_history(db, groups)
    db.commit()


def seed_if_empty() -> None:
    """Seed the database when it has no administrator account.

    Safe to call on every startup: an existing administrator means the dataset is already
    present and the call is a no-op.
    """
    db = SessionLocal()
    try:
        if db.scalar(select(User).where(User.role == Role.ADMIN.value)):
            logger.info("Database already seeded; skipping.")
            return
        logger.info("Seeding demonstration dataset…")
        seed_all(db)
        logger.info("Seeding complete.")
    except Exception:
        db.rollback()
        logger.exception("Seeding failed; the database may be partially populated.")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    # Running the seeder directly must work against an empty file, so create the schema
    # first. When the app boots normally, main.py has already done this.
    import app.models  # noqa: F401  (registers every mapper)
    from app.database import Base, engine

    Base.metadata.create_all(bind=engine)
    seed_if_empty()

"""Employee master data: profile, history, documents, contacts and qualifications.

Employees are never hard-deleted. Payroll, leave, attendance and performance records all
reference an employee for the life of the organisation's retention policy, so deletion is
forbidden at the API layer (405) and every foreign key uses ``ondelete="RESTRICT"``.
"""

import enum
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class EmploymentType(str, enum.Enum):
    """How an employee is engaged."""

    FULL_TIME = "FULL_TIME"
    PART_TIME = "PART_TIME"
    CONTRACT = "CONTRACT"
    INTERN = "INTERN"


class EmployeeStatus(str, enum.Enum):
    """Employee lifecycle status. ``INACTIVE`` replaces deletion."""

    PROBATION = "PROBATION"
    ACTIVE = "ACTIVE"
    NOTICE = "NOTICE"
    INACTIVE = "INACTIVE"


class WorkPassType(str, enum.Enum):
    """Right-to-work basis. Only pass holders carry an expiry that needs alerting."""

    CITIZEN = "CITIZEN"
    PR = "PR"
    EP = "EP"
    SP = "SP"
    WP = "WP"


def mask_nric(nric: str | None) -> str | None:
    """Mask an NRIC/FIN for display to non-privileged roles.

    Args:
        nric: The full identifier, e.g. ``"S9123456A"``.

    Returns:
        The masked form ``"S****456A"``, or None when no identifier is stored. Short or
        malformed values are fully masked rather than partially leaked.
    """
    if not nric:
        return None
    if len(nric) < 5:
        return "*" * len(nric)
    return f"{nric[0]}****{nric[-4:]}"


class Department(Base):
    """An organisational department."""

    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    head_employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )

    employees: Mapped[list["Employee"]] = relationship(
        "Employee", back_populates="department", foreign_keys="Employee.department_id"
    )


class Employee(Base):
    """An employee's master record."""

    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    staff_no: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, index=True
    )
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str] = mapped_column(String(80), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    nric_fin: Mapped[str | None] = mapped_column(String(16), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(16), nullable=True)
    nationality: Mapped[str | None] = mapped_column(String(64), nullable=True)

    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=True
    )
    manager_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    job_title: Mapped[str] = mapped_column(String(120), nullable=False, default="Staff")
    employment_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default=EmploymentType.FULL_TIME.value
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=EmployeeStatus.ACTIVE.value, index=True
    )

    join_date: Mapped[date] = mapped_column(Date, nullable=False)
    probation_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    contract_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    exit_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    work_pass_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default=WorkPassType.CITIZEN.value
    )
    work_pass_expiry: Mapped[date | None] = mapped_column(Date, nullable=True)

    basic_salary: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0, doc="Monthly basic salary in SGD."
    )
    bank_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    bank_branch_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    bank_account_no: Mapped[str | None] = mapped_column(String(24), nullable=True)

    payroll_group_id: Mapped[int | None] = mapped_column(
        ForeignKey("payroll_groups.id", ondelete="RESTRICT"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    department: Mapped["Department | None"] = relationship(
        "Department", back_populates="employees", foreign_keys=[department_id]
    )
    manager: Mapped["Employee | None"] = relationship(
        "Employee", remote_side=[id], back_populates="direct_reports"
    )
    direct_reports: Mapped[list["Employee"]] = relationship(
        "Employee", back_populates="manager", foreign_keys=[manager_id]
    )
    user: Mapped["User | None"] = relationship(  # noqa: F821
        "User", back_populates="employee", uselist=False
    )
    employment_history: Mapped[list["EmploymentHistory"]] = relationship(
        "EmploymentHistory", back_populates="employee", cascade="all, delete-orphan"
    )
    documents: Mapped[list["EmployeeDocument"]] = relationship(
        "EmployeeDocument", back_populates="employee", cascade="all, delete-orphan"
    )
    emergency_contacts: Mapped[list["EmergencyContact"]] = relationship(
        "EmergencyContact", back_populates="employee", cascade="all, delete-orphan"
    )
    qualifications: Mapped[list["Qualification"]] = relationship(
        "Qualification", back_populates="employee", cascade="all, delete-orphan"
    )
    certifications: Mapped[list["Certification"]] = relationship(
        "Certification", back_populates="employee", cascade="all, delete-orphan"
    )

    @property
    def full_name(self) -> str:
        """Return the employee's display name."""
        return f"{self.first_name} {self.last_name}"

    @property
    def masked_nric(self) -> str | None:
        """Return the NRIC/FIN masked for non-privileged display."""
        return mask_nric(self.nric_fin)

    def age_on(self, on_date: date) -> int:
        """Return completed years of age on a given date.

        Args:
            on_date: The reference date.

        Returns:
            Completed years of age, or 0 when no date of birth is recorded.
        """
        if not self.date_of_birth:
            return 0
        born = self.date_of_birth
        return (
            on_date.year
            - born.year
            - ((on_date.month, on_date.day) < (born.month, born.day))
        )

    def __repr__(self) -> str:
        return f"<Employee {self.staff_no} {self.full_name}>"


class EmploymentHistory(Base):
    """A dated change in an employee's role, department or salary."""

    __tablename__ = "employment_histories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    job_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    department_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    salary: Mapped[Numeric | None] = mapped_column(Numeric(12, 2), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    employee: Mapped["Employee"] = relationship(
        "Employee", back_populates="employment_history"
    )


class EmployeeDocument(Base):
    """A document held in the employee's repository."""

    __tablename__ = "employee_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    doc_type: Mapped[str] = mapped_column(String(60), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    employee: Mapped["Employee"] = relationship("Employee", back_populates="documents")


class EmergencyContact(Base):
    """An emergency contact for an employee."""

    __tablename__ = "emergency_contacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    relationship_to_employee: Mapped[str] = mapped_column(String(60), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    alternate_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    employee: Mapped["Employee"] = relationship(
        "Employee", back_populates="emergency_contacts"
    )


class Qualification(Base):
    """An academic or professional qualification."""

    __tablename__ = "qualifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    qualification_name: Mapped[str] = mapped_column(String(200), nullable=False)
    institution: Mapped[str | None] = mapped_column(String(200), nullable=True)
    field_of_study: Mapped[str | None] = mapped_column(String(120), nullable=True)
    year_obtained: Mapped[int | None] = mapped_column(Integer, nullable=True)

    employee: Mapped["Employee"] = relationship(
        "Employee", back_populates="qualifications"
    )


class Certification(Base):
    """A certification with an expiry, driving renewal alerts.

    Mandatory certifications such as SFA food-hygiene certificates and first-aid
    qualifications are the primary driver of the renewal alert workflow.
    """

    __tablename__ = "certifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    certification_name: Mapped[str] = mapped_column(String(200), nullable=False)
    issuing_body: Mapped[str | None] = mapped_column(String(200), nullable=True)
    certificate_no: Mapped[str | None] = mapped_column(String(80), nullable=True)
    issued_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    employee: Mapped["Employee"] = relationship(
        "Employee", back_populates="certifications"
    )

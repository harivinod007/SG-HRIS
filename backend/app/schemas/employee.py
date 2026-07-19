"""Employee, department and related request/response schemas.

NRIC/FIN is masked by default. Only :class:`EmployeeSensitiveRead` exposes the full
identifier and the salary, and only privileged roles receive that variant.
"""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.employee import EmploymentType, EmployeeStatus, WorkPassType
from app.schemas.common import MoneyCents


class DepartmentBase(BaseModel):
    """Fields common to department create and update."""

    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=16)
    description: str | None = None
    head_employee_id: int | None = None


class DepartmentCreate(DepartmentBase):
    """Payload for creating a department."""


class DepartmentUpdate(BaseModel):
    """Partial update for a department."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    head_employee_id: int | None = None


class DepartmentRead(DepartmentBase):
    """A department as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_count: int = 0


class EmergencyContactBase(BaseModel):
    """Fields common to emergency contact create and update."""

    name: str = Field(min_length=1, max_length=120)
    relationship_to_employee: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=1, max_length=32)
    alternate_phone: str | None = None
    is_primary: bool = False


class EmergencyContactCreate(EmergencyContactBase):
    """Payload for adding an emergency contact."""


class EmergencyContactRead(EmergencyContactBase):
    """An emergency contact as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int


class QualificationBase(BaseModel):
    """Fields common to qualification create and read."""

    qualification_name: str = Field(min_length=1, max_length=200)
    institution: str | None = None
    field_of_study: str | None = None
    year_obtained: int | None = Field(default=None, ge=1900, le=2100)


class QualificationCreate(QualificationBase):
    """Payload for adding a qualification."""


class QualificationRead(QualificationBase):
    """A qualification as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int


class CertificationBase(BaseModel):
    """Fields common to certification create and read."""

    certification_name: str = Field(min_length=1, max_length=200)
    issuing_body: str | None = None
    certificate_no: str | None = None
    issued_on: date | None = None
    expires_on: date | None = None
    is_mandatory: bool = False


class CertificationCreate(CertificationBase):
    """Payload for adding a certification."""


class CertificationRead(CertificationBase):
    """A certification as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    days_to_expiry: int | None = None


class EmploymentHistoryRead(BaseModel):
    """One dated employment event."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    effective_date: date
    event_type: str
    job_title: str | None = None
    department_name: str | None = None
    salary: MoneyCents | None = None
    remarks: str | None = None


class EmployeeDocumentRead(BaseModel):
    """A document in the employee repository."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    doc_type: str
    file_name: str
    file_size_bytes: int
    uploaded_at: datetime
    expires_on: date | None = None


class EmployeeDocumentCreate(BaseModel):
    """Payload for registering a document against an employee."""

    doc_type: str = Field(min_length=1, max_length=60)
    file_name: str = Field(min_length=1, max_length=255)
    file_size_bytes: int = Field(default=0, ge=0)
    expires_on: date | None = None


class EmployeeCreate(BaseModel):
    """Payload for creating an employee.

    Creating an employee automatically opens an onboarding case and notifies IT and the
    hiring manager, per the specification's worked example.
    """

    staff_no: str = Field(min_length=1, max_length=32)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    phone: str | None = None
    nric_fin: str | None = Field(default=None, max_length=16)
    date_of_birth: date | None = None
    gender: str | None = None
    nationality: str | None = None
    department_id: int | None = None
    manager_id: int | None = None
    job_title: str = Field(default="Staff", max_length=120)
    employment_type: EmploymentType = EmploymentType.FULL_TIME
    status: EmployeeStatus = EmployeeStatus.ACTIVE
    join_date: date
    probation_end_date: date | None = None
    contract_end_date: date | None = None
    work_pass_type: WorkPassType = WorkPassType.CITIZEN
    work_pass_expiry: date | None = None
    basic_salary: MoneyCents = 0
    bank_code: str | None = None
    bank_branch_code: str | None = None
    bank_account_no: str | None = None
    payroll_group_id: int | None = None

    @field_validator("basic_salary")
    @classmethod
    def _salary_not_negative(cls, value: int) -> int:
        """Reject a negative salary.

        Args:
            value: The salary in cents.

        Returns:
            The validated salary.

        Raises:
            ValueError: If the salary is negative.
        """
        if value < 0:
            raise ValueError("Basic salary cannot be negative")
        return value


class EmployeeUpdate(BaseModel):
    """Partial update for an employee. Every field is optional."""

    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    email: EmailStr | None = None
    phone: str | None = None
    date_of_birth: date | None = None
    gender: str | None = None
    nationality: str | None = None
    department_id: int | None = None
    manager_id: int | None = None
    job_title: str | None = None
    employment_type: EmploymentType | None = None
    status: EmployeeStatus | None = None
    probation_end_date: date | None = None
    contract_end_date: date | None = None
    exit_date: date | None = None
    work_pass_type: WorkPassType | None = None
    work_pass_expiry: date | None = None
    basic_salary: MoneyCents | None = None
    bank_code: str | None = None
    bank_branch_code: str | None = None
    bank_account_no: str | None = None
    payroll_group_id: int | None = None


class EmployeeRead(BaseModel):
    """An employee as returned to any authorised caller.

    The NRIC/FIN is masked and the salary is omitted. Privileged roles receive
    :class:`EmployeeSensitiveRead` instead.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    staff_no: str
    first_name: str
    last_name: str
    full_name: str
    email: str
    phone: str | None = None
    masked_nric: str | None = None
    department_id: int | None = None
    department_name: str | None = None
    manager_id: int | None = None
    manager_name: str | None = None
    job_title: str
    employment_type: str
    status: str
    join_date: date
    probation_end_date: date | None = None
    contract_end_date: date | None = None
    exit_date: date | None = None
    work_pass_type: str
    work_pass_expiry: date | None = None


class EmployeeSensitiveRead(EmployeeRead):
    """An employee including salary and the unmasked identifier.

    Returned only to ADMIN, HR_MANAGER and PAYROLL_OFFICER.
    """

    nric_fin: str | None = None
    date_of_birth: date | None = None
    nationality: str | None = None
    basic_salary: MoneyCents = 0
    bank_code: str | None = None
    bank_branch_code: str | None = None
    bank_account_no: str | None = None
    payroll_group_id: int | None = None


class OrgChartNode(BaseModel):
    """One node in the management hierarchy.

    An employee whose manager is INACTIVE still appears — the subtree is never dropped.
    """

    id: int
    staff_no: str
    full_name: str
    job_title: str
    department_name: str | None = None
    status: str
    reports: list["OrgChartNode"] = Field(default_factory=list)


OrgChartNode.model_rebuild()

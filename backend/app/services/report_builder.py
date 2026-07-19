"""The ad-hoc and standard reporting engine.

Everything here is built from a WHITELISTED registry (:data:`REGISTRY`). An ad-hoc query can
never express arbitrary SQL: every entity, field, filter field and operator is validated
against the registry before a single SQLAlchemy expression is built. This is the
SQL-injection guard for the ReportBuilder feature — treat it as security-critical.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.models.attendance import AttendanceRecord, OvertimeRequest
from app.models.claims import Claim, ClaimStatus, ClaimType
from app.models.employee import Department, Employee, EmployeeStatus
from app.models.leave import LeaveBalance, LeaveRequest, LeaveRequestStatus, LeaveType
from app.models.payroll import PayrollGroup, PayrollRun, Payslip
from app.models.recruitment import Candidate, Vacancy, VacancyStatus
from app.models.training import (
    EnrolmentStatus,
    TrainingCourse,
    TrainingEnrolment,
    TrainingRecord,
)
from app.security import Role
from app.services.alerts import upcoming_items
from app.services.money import round_sgd, to_cents

#: Hard cap on rows returned by any single report, ad-hoc or standard.
MAX_ROWS = 10_000

#: Every filter operator the ReportBuilder UI may offer.
ALL_OPERATORS: frozenset[str] = frozenset(
    {"eq", "ne", "gt", "gte", "lt", "lte", "contains", "in", "between", "is_null"}
)

#: Operators permitted per field type. A registry field only exposes the subset that makes
#: sense for its type — e.g. ``contains`` is never offered on a date column.
_OPERATORS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "string": ("eq", "ne", "contains", "in", "is_null"),
    "integer": ("eq", "ne", "gt", "gte", "lt", "lte", "in", "between", "is_null"),
    "decimal": ("eq", "ne", "gt", "gte", "lt", "lte", "in", "between", "is_null"),
    "money": ("eq", "ne", "gt", "gte", "lt", "lte", "in", "between", "is_null"),
    "date": ("eq", "ne", "gt", "gte", "lt", "lte", "between", "is_null"),
    "datetime": ("eq", "ne", "gt", "gte", "lt", "lte", "between", "is_null"),
    "boolean": ("eq", "ne", "is_null"),
}

_HR_ROLES = frozenset({Role.ADMIN.value, Role.HR_MANAGER.value, Role.HR_EXEC.value})
_PAYROLL_ROLES = frozenset(
    {Role.ADMIN.value, Role.HR_MANAGER.value, Role.PAYROLL_OFFICER.value}
)


class ReportBuilderError(ValueError):
    """Base class for every ad-hoc report validation failure."""


class UnknownEntityError(ReportBuilderError):
    """Raised when the requested entity is not in the registry."""


class UnknownFieldError(ReportBuilderError):
    """Raised when a requested field is not selectable/filterable/sortable on the entity."""


class UnknownOperatorError(ReportBuilderError):
    """Raised when a filter operator is unknown, wrong-shaped, or not permitted for a field."""


class ForbiddenEntityError(ReportBuilderError):
    """Raised when the caller's role may not read the requested entity or report."""


@dataclass(frozen=True)
class FieldSpec:
    """One field a registry entity exposes to the ReportBuilder."""

    name: str
    column: InstrumentedAttribute
    label: str
    type_: str
    selectable: bool = True
    filterable: bool = True

    @property
    def operators(self) -> tuple[str, ...]:
        """Return the operators permitted on this field, by its type."""
        return _OPERATORS_BY_TYPE.get(self.type_, ())


@dataclass(frozen=True)
class EntitySpec:
    """One whitelisted, role-gated entity."""

    key: str
    label: str
    model: type
    fields: dict[str, FieldSpec]
    allowed_roles: frozenset[str]


@dataclass
class ColumnMeta:
    """Column metadata accompanying a report result, driving XLSX headers and formatting."""

    name: str
    label: str
    type: str


@dataclass
class ReportResult:
    """The outcome of running an ad-hoc or standard report."""

    columns: list[ColumnMeta]
    rows: list[dict[str, Any]]
    total: int
    truncated: bool


def _f(
    name: str,
    column: InstrumentedAttribute,
    label: str,
    type_: str,
    *,
    selectable: bool = True,
    filterable: bool = True,
) -> tuple[str, FieldSpec]:
    """Build a ``(name, FieldSpec)`` pair for compact registry construction."""
    return name, FieldSpec(
        name, column, label, type_, selectable=selectable, filterable=filterable
    )


#: The whitelisted entity registry. This is the ONLY source of what an ad-hoc query may touch.
REGISTRY: dict[str, EntitySpec] = {
    "employees": EntitySpec(
        key="employees",
        label="Employees",
        model=Employee,
        # Salary and unmasked identifiers are deliberately excluded — HR_EXEC (who can read
        # this entity) is not in SENSITIVE_DATA_ROLES, so the report surface must not leak
        # what the record surface already masks.
        fields=dict(
            [
                _f("id", Employee.id, "ID", "integer"),
                _f("staff_no", Employee.staff_no, "Staff No", "string"),
                _f("first_name", Employee.first_name, "First Name", "string"),
                _f("last_name", Employee.last_name, "Last Name", "string"),
                _f("email", Employee.email, "Email", "string"),
                _f("phone", Employee.phone, "Phone", "string"),
                _f("department_id", Employee.department_id, "Department ID", "integer"),
                _f("manager_id", Employee.manager_id, "Manager ID", "integer"),
                _f("job_title", Employee.job_title, "Job Title", "string"),
                _f(
                    "employment_type",
                    Employee.employment_type,
                    "Employment Type",
                    "string",
                ),
                _f("status", Employee.status, "Status", "string"),
                _f("join_date", Employee.join_date, "Join Date", "date"),
                _f(
                    "probation_end_date",
                    Employee.probation_end_date,
                    "Probation End Date",
                    "date",
                ),
                _f(
                    "contract_end_date",
                    Employee.contract_end_date,
                    "Contract End Date",
                    "date",
                ),
                _f("exit_date", Employee.exit_date, "Exit Date", "date"),
                _f(
                    "work_pass_type",
                    Employee.work_pass_type,
                    "Work Pass Type",
                    "string",
                ),
                _f(
                    "work_pass_expiry",
                    Employee.work_pass_expiry,
                    "Work Pass Expiry",
                    "date",
                ),
            ]
        ),
        allowed_roles=_HR_ROLES,
    ),
    "payslips": EntitySpec(
        key="payslips",
        label="Payslips",
        model=Payslip,
        fields=dict(
            [
                _f("id", Payslip.id, "ID", "integer"),
                _f(
                    "payroll_run_id",
                    Payslip.payroll_run_id,
                    "Payroll Run ID",
                    "integer",
                ),
                _f("employee_id", Payslip.employee_id, "Employee ID", "integer"),
                _f("basic_salary", Payslip.basic_salary, "Basic Salary", "money"),
                _f("allowances", Payslip.allowances, "Allowances", "money"),
                _f("overtime_pay", Payslip.overtime_pay, "Overtime Pay", "money"),
                _f("gross", Payslip.gross, "Gross", "money"),
                _f("cpf_employee", Payslip.cpf_employee, "CPF Employee", "money"),
                _f("cpf_employer", Payslip.cpf_employer, "CPF Employer", "money"),
                _f(
                    "other_deductions",
                    Payslip.other_deductions,
                    "Other Deductions",
                    "money",
                ),
                _f(
                    "total_deductions",
                    Payslip.total_deductions,
                    "Total Deductions",
                    "money",
                ),
                _f("net_pay", Payslip.net_pay, "Net Pay", "money"),
                _f("ordinary_wages", Payslip.ordinary_wages, "Ordinary Wages", "money"),
                _f(
                    "additional_wages",
                    Payslip.additional_wages,
                    "Additional Wages",
                    "money",
                ),
                _f("prorated", Payslip.prorated, "Prorated", "boolean"),
            ]
        ),
        allowed_roles=_PAYROLL_ROLES,
    ),
    "leave_requests": EntitySpec(
        key="leave_requests",
        label="Leave Requests",
        model=LeaveRequest,
        fields=dict(
            [
                _f("id", LeaveRequest.id, "ID", "integer"),
                _f("employee_id", LeaveRequest.employee_id, "Employee ID", "integer"),
                _f(
                    "leave_type_id",
                    LeaveRequest.leave_type_id,
                    "Leave Type ID",
                    "integer",
                ),
                _f("start_date", LeaveRequest.start_date, "Start Date", "date"),
                _f("end_date", LeaveRequest.end_date, "End Date", "date"),
                _f("is_half_day", LeaveRequest.is_half_day, "Half Day", "boolean"),
                _f(
                    "days_requested",
                    LeaveRequest.days_requested,
                    "Days Requested",
                    "decimal",
                ),
                _f("status", LeaveRequest.status, "Status", "string"),
                _f("approver_id", LeaveRequest.approver_id, "Approver ID", "integer"),
                _f("decided_at", LeaveRequest.decided_at, "Decided At", "datetime"),
                _f("created_at", LeaveRequest.created_at, "Created At", "datetime"),
            ]
        ),
        allowed_roles=_HR_ROLES,
    ),
    "claims": EntitySpec(
        key="claims",
        label="Claims",
        model=Claim,
        fields=dict(
            [
                _f("id", Claim.id, "ID", "integer"),
                _f("employee_id", Claim.employee_id, "Employee ID", "integer"),
                _f("claim_type_id", Claim.claim_type_id, "Claim Type ID", "integer"),
                _f("claim_date", Claim.claim_date, "Claim Date", "date"),
                _f("amount", Claim.amount, "Amount", "money"),
                _f("description", Claim.description, "Description", "string"),
                _f("status", Claim.status, "Status", "string"),
                _f("approver_id", Claim.approver_id, "Approver ID", "integer"),
                _f("decided_at", Claim.decided_at, "Decided At", "datetime"),
                _f("created_at", Claim.created_at, "Created At", "datetime"),
            ]
        ),
        allowed_roles=_HR_ROLES,
    ),
    "attendance_records": EntitySpec(
        key="attendance_records",
        label="Attendance Records",
        model=AttendanceRecord,
        fields=dict(
            [
                _f("id", AttendanceRecord.id, "ID", "integer"),
                _f(
                    "employee_id",
                    AttendanceRecord.employee_id,
                    "Employee ID",
                    "integer",
                ),
                _f("work_date", AttendanceRecord.work_date, "Work Date", "date"),
                _f("clock_in", AttendanceRecord.clock_in, "Clock In", "datetime"),
                _f("clock_out", AttendanceRecord.clock_out, "Clock Out", "datetime"),
                _f(
                    "worked_hours",
                    AttendanceRecord.worked_hours,
                    "Worked Hours",
                    "decimal",
                ),
                _f(
                    "late_minutes",
                    AttendanceRecord.late_minutes,
                    "Late Minutes",
                    "integer",
                ),
                _f("is_absent", AttendanceRecord.is_absent, "Absent", "boolean"),
            ]
        ),
        allowed_roles=_HR_ROLES,
    ),
    "training_records": EntitySpec(
        key="training_records",
        label="Training Records",
        model=TrainingRecord,
        fields=dict(
            [
                _f("id", TrainingRecord.id, "ID", "integer"),
                _f("employee_id", TrainingRecord.employee_id, "Employee ID", "integer"),
                _f(
                    "training_course_id",
                    TrainingRecord.training_course_id,
                    "Course ID",
                    "integer",
                ),
                _f("completed_on", TrainingRecord.completed_on, "Completed On", "date"),
                _f("score", TrainingRecord.score, "Score", "decimal"),
                _f("result", TrainingRecord.result, "Result", "string"),
                _f(
                    "certificate_no",
                    TrainingRecord.certificate_no,
                    "Certificate No",
                    "string",
                ),
                _f("expires_on", TrainingRecord.expires_on, "Expires On", "date"),
                _f("created_at", TrainingRecord.created_at, "Created At", "datetime"),
            ]
        ),
        allowed_roles=_HR_ROLES,
    ),
    "candidates": EntitySpec(
        key="candidates",
        label="Candidates",
        model=Candidate,
        fields=dict(
            [
                _f("id", Candidate.id, "ID", "integer"),
                _f("first_name", Candidate.first_name, "First Name", "string"),
                _f("last_name", Candidate.last_name, "Last Name", "string"),
                _f("email", Candidate.email, "Email", "string"),
                _f("phone", Candidate.phone, "Phone", "string"),
                _f(
                    "current_employer",
                    Candidate.current_employer,
                    "Current Employer",
                    "string",
                ),
                _f(
                    "years_experience",
                    Candidate.years_experience,
                    "Years Experience",
                    "integer",
                ),
                _f("created_at", Candidate.created_at, "Created At", "datetime"),
            ]
        ),
        allowed_roles=_HR_ROLES,
    ),
}


def get_entity(entity_key: str) -> EntitySpec:
    """Look up a registry entity by key.

    Args:
        entity_key: The entity's registry key.

    Returns:
        The entity's specification.

    Raises:
        UnknownEntityError: If ``entity_key`` names anything outside the registry.
    """
    entity = REGISTRY.get(entity_key)
    if entity is None:
        raise UnknownEntityError(f"Unknown report entity '{entity_key}'")
    return entity


def assert_role_allowed(entity: EntitySpec, role: str) -> None:
    """Raise unless ``role`` may read ``entity``.

    Args:
        entity: The entity being read.
        role: The caller's role value.

    Raises:
        ForbiddenEntityError: If the role is not entitled to this entity.
    """
    if role not in entity.allowed_roles:
        raise ForbiddenEntityError(f"Role '{role}' may not read entity '{entity.key}'")


def describe_registry(role: str | None = None) -> list[EntitySpec]:
    """Return the entities the ReportBuilder UI should render, optionally filtered by role.

    Args:
        role: When given, only entities readable by this role are returned.

    Returns:
        The matching entity specifications.
    """
    entities = list(REGISTRY.values())
    if role is not None:
        entities = [entity for entity in entities if role in entity.allowed_roles]
    return entities


def _resolve_field(entity: EntitySpec, name: str) -> FieldSpec:
    """Resolve a field name against an entity's registry, or raise naming the offender.

    Args:
        entity: The entity being queried.
        name: The requested field name.

    Returns:
        The field's specification.

    Raises:
        UnknownFieldError: If ``name`` is not a field of ``entity``.
    """
    spec = entity.fields.get(name)
    if spec is None:
        raise UnknownFieldError(f"Unknown field '{name}' for entity '{entity.key}'")
    return spec


def _coerce_scalar(spec: FieldSpec, raw: Any) -> Any:
    """Coerce one raw filter value to the Python type matching a field's column.

    Args:
        spec: The field being filtered.
        raw: The raw value from the request payload.

    Returns:
        The coerced value.

    Raises:
        UnknownOperatorError: If ``raw`` cannot be coerced to the field's type.
    """
    if raw is None:
        return None
    try:
        if spec.type_ == "date":
            return raw if isinstance(raw, date) else date.fromisoformat(str(raw))
        if spec.type_ == "datetime":
            return (
                raw if isinstance(raw, datetime) else datetime.fromisoformat(str(raw))
            )
        if spec.type_ == "money":
            # Money arrives as integer cents on the wire, matching every other endpoint.
            return Decimal(int(raw)) / 100
        if spec.type_ == "decimal":
            return raw if isinstance(raw, Decimal) else Decimal(str(raw))
        if spec.type_ == "integer":
            return int(raw)
        if spec.type_ == "boolean":
            return bool(raw)
        return str(raw)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise UnknownOperatorError(
            f"Value {raw!r} is not valid for field '{spec.name}' (type {spec.type_})"
        ) from exc


def _coerce_filter_value(spec: FieldSpec, operator: str, value: Any) -> Any:
    """Coerce a filter's value according to its operator's expected shape.

    Args:
        spec: The field being filtered.
        operator: The filter operator.
        value: The raw value from the request payload.

    Returns:
        The coerced value: None for ``is_null``, a coerced list for ``in``/``between``, or a
        single coerced scalar otherwise.

    Raises:
        UnknownOperatorError: If ``in``/``between`` is used without a correctly-shaped list.
    """
    if operator == "is_null":
        return value
    if operator == "in":
        if not isinstance(value, list) or not value:
            raise UnknownOperatorError(
                f"Operator 'in' on field '{spec.name}' requires a non-empty list value"
            )
        return [_coerce_scalar(spec, item) for item in value]
    if operator == "between":
        if not isinstance(value, list) or len(value) != 2:
            raise UnknownOperatorError(
                f"Operator 'between' on field '{spec.name}' requires a "
                "two-element [low, high] list"
            )
        return [_coerce_scalar(spec, item) for item in value]
    return _coerce_scalar(spec, value)


def _apply_operator(column: InstrumentedAttribute, operator: str, value: Any) -> Any:
    """Build the SQLAlchemy boolean expression for one validated filter clause.

    Args:
        column: The column being filtered.
        operator: The filter operator, already validated against the field's registry.
        value: The already-coerced comparison value.

    Returns:
        A SQLAlchemy boolean expression.
    """
    if operator == "eq":
        return column == value
    if operator == "ne":
        return column != value
    if operator == "gt":
        return column > value
    if operator == "gte":
        return column >= value
    if operator == "lt":
        return column < value
    if operator == "lte":
        return column <= value
    if operator == "contains":
        return column.ilike(f"%{value}%")
    if operator == "in":
        return column.in_(value)
    if operator == "between":
        return column.between(value[0], value[1])
    # operator == "is_null"
    wants_null = True if value is None else bool(value)
    return column.is_(None) if wants_null else column.is_not(None)


def _build_filter_expr(entity: EntitySpec, raw_filter: dict[str, Any]) -> Any:
    """Validate and compile one ad-hoc filter clause into a SQLAlchemy expression.

    Args:
        entity: The entity being queried.
        raw_filter: A ``{"field": ..., "operator": ..., "value": ...}`` mapping.

    Returns:
        A SQLAlchemy boolean expression.

    Raises:
        UnknownFieldError: If the filter field is missing, unknown, or not filterable.
        UnknownOperatorError: If the operator is unknown or not permitted on this field.
    """
    name = raw_filter.get("field")
    operator = raw_filter.get("operator")
    value = raw_filter.get("value")

    if not name:
        raise UnknownFieldError("A filter clause is missing its 'field' name")
    spec = _resolve_field(entity, name)
    if not spec.filterable:
        raise UnknownFieldError(
            f"Field '{name}' on entity '{entity.key}' is not filterable"
        )

    if operator not in ALL_OPERATORS:
        raise UnknownOperatorError(f"Unknown filter operator '{operator}'")
    if operator not in spec.operators:
        raise UnknownOperatorError(
            f"Operator '{operator}' is not permitted on field '{name}' (type {spec.type_})"
        )

    coerced = _coerce_filter_value(spec, operator, value)
    return _apply_operator(spec.column, operator, coerced)


def _serialise_value(spec: FieldSpec, value: Any) -> Any:
    """Serialise one field's ORM value for the JSON/XLSX boundary.

    Args:
        spec: The field's specification.
        value: The raw ORM value.

    Returns:
        Money fields become integer cents (matching every other endpoint); other decimals
        become floats; everything else passes through unchanged.
    """
    if value is None:
        return None
    if spec.type_ == "money":
        return to_cents(value)
    if spec.type_ == "decimal":
        return float(value)
    return value


def _parse_sort(sort: list[str]) -> list[tuple[str, bool]]:
    """Parse sort keys into ``(field_name, descending)`` pairs.

    Args:
        sort: Sort keys, each optionally prefixed with ``-`` for descending.

    Returns:
        The parsed pairs, in the given order.
    """
    parsed = []
    for key in sort:
        if key.startswith("-"):
            parsed.append((key[1:], True))
        else:
            parsed.append((key, False))
    return parsed


def run_adhoc(
    db: Session,
    role: str,
    entity_key: str,
    fields: list[str],
    filters: list[dict[str, Any]],
    group_by: list[str] | None,
    sort: list[str] | None,
) -> ReportResult:
    """Run a validated ad-hoc report against the whitelisted registry.

    Args:
        db: The request database session.
        role: The caller's role value, checked against the entity's ``allowed_roles``.
        entity_key: The registry entity key.
        fields: The columns to select (ignored, and replaced with every selectable field, if
            empty). Ignored entirely when ``group_by`` is set.
        filters: Filter clauses as ``{"field", "operator", "value"}`` mappings.
        group_by: Optional field names to group by; when set, rows carry those fields plus a
            ``count`` aggregate.
        sort: Optional sort keys, each optionally prefixed with ``-`` for descending.

    Returns:
        The report result, capped at :data:`MAX_ROWS` rows with ``truncated`` set when the
        cap was hit.

    Raises:
        UnknownEntityError: If ``entity_key`` is not in the registry.
        ForbiddenEntityError: If ``role`` may not read this entity.
        UnknownFieldError: If a field, filter field, group-by field or sort field is unknown.
        UnknownOperatorError: If a filter operator is unknown or wrongly shaped.
    """
    entity = get_entity(entity_key)
    assert_role_allowed(entity, role)

    filter_exprs = [_build_filter_expr(entity, raw) for raw in filters]
    sort_specs = _parse_sort(sort or [])

    if group_by:
        for name in group_by:
            _resolve_field(entity, name)
        for name, _descending in sort_specs:
            if name != "count" and name not in group_by:
                raise UnknownFieldError(
                    f"Sort field '{name}' must be one of the group_by fields or 'count'"
                )
        rows, truncated = _run_grouped(db, entity, group_by, filter_exprs, sort_specs)
        columns = [
            ColumnMeta(name, entity.fields[name].label, entity.fields[name].type_)
            for name in group_by
        ] + [ColumnMeta("count", "Count", "integer")]
    else:
        field_names = fields or [
            name for name, spec in entity.fields.items() if spec.selectable
        ]
        for name in field_names:
            spec = _resolve_field(entity, name)
            if not spec.selectable:
                raise UnknownFieldError(
                    f"Field '{name}' on entity '{entity.key}' is not selectable"
                )
        for name, _descending in sort_specs:
            _resolve_field(entity, name)

        rows, truncated = _run_plain(db, entity, field_names, filter_exprs, sort_specs)
        columns = [
            ColumnMeta(name, entity.fields[name].label, entity.fields[name].type_)
            for name in field_names
        ]

    return ReportResult(
        columns=columns, rows=rows, total=len(rows), truncated=truncated
    )


def _run_plain(
    db: Session,
    entity: EntitySpec,
    field_names: list[str],
    filter_exprs: list[Any],
    sort_specs: list[tuple[str, bool]],
) -> tuple[list[dict[str, Any]], bool]:
    """Execute a non-grouped ad-hoc query and serialise the result rows.

    Args:
        db: The request database session.
        entity: The entity being queried.
        field_names: The validated field names to select.
        filter_exprs: Already-compiled filter expressions.
        sort_specs: Already-validated ``(field_name, descending)`` sort pairs.

    Returns:
        A tuple of the serialised rows (capped at :data:`MAX_ROWS`) and whether the cap was
        hit.
    """
    columns = [entity.fields[name].column.label(name) for name in field_names]
    stmt = select(*columns)
    for expr in filter_exprs:
        stmt = stmt.where(expr)
    for name, descending in sort_specs:
        column = entity.fields[name].column
        stmt = stmt.order_by(column.desc() if descending else column.asc())
    stmt = stmt.limit(MAX_ROWS + 1)

    result = db.execute(stmt).mappings().all()
    truncated = len(result) > MAX_ROWS
    capped = result[:MAX_ROWS]
    rows = [
        {name: _serialise_value(entity.fields[name], row[name]) for name in field_names}
        for row in capped
    ]
    return rows, truncated


def _run_grouped(
    db: Session,
    entity: EntitySpec,
    group_by: list[str],
    filter_exprs: list[Any],
    sort_specs: list[tuple[str, bool]],
) -> tuple[list[dict[str, Any]], bool]:
    """Execute a grouped (aggregate count) ad-hoc query and serialise the result rows.

    Args:
        db: The request database session.
        entity: The entity being queried.
        group_by: The validated field names to group by.
        filter_exprs: Already-compiled filter expressions.
        sort_specs: Already-validated ``(field_name_or_'count', descending)`` sort pairs.

    Returns:
        A tuple of the serialised rows (capped at :data:`MAX_ROWS`) and whether the cap was
        hit.
    """
    group_columns = [entity.fields[name].column.label(name) for name in group_by]
    count_column = func.count().label("count")
    stmt = select(*group_columns, count_column)
    for expr in filter_exprs:
        stmt = stmt.where(expr)
    stmt = stmt.group_by(*[entity.fields[name].column for name in group_by])
    for name, descending in sort_specs:
        column = count_column if name == "count" else entity.fields[name].column
        stmt = stmt.order_by(column.desc() if descending else column.asc())
    stmt = stmt.limit(MAX_ROWS + 1)

    result = db.execute(stmt).mappings().all()
    truncated = len(result) > MAX_ROWS
    capped = result[:MAX_ROWS]
    rows = []
    for row in capped:
        serialised = {
            name: _serialise_value(entity.fields[name], row[name]) for name in group_by
        }
        serialised["count"] = row["count"]
        rows.append(serialised)
    return rows, truncated


@dataclass
class StandardReportSpec:
    """One entry in the catalogue of pre-built standard reports."""

    key: str
    name: str
    description: str
    allowed_roles: frozenset[str]
    builder: Callable[[Session], tuple[list[ColumnMeta], list[dict[str, Any]]]]


def _headcount_by_department(
    db: Session,
) -> tuple[list[ColumnMeta], list[dict[str, Any]]]:
    """Build the headcount-by-department standard report."""
    columns = [
        ColumnMeta("department_name", "Department", "string"),
        ColumnMeta("headcount", "Headcount", "integer"),
    ]
    dept_name = func.coalesce(Department.name, "Unassigned").label("department_name")
    rows_raw = db.execute(
        select(dept_name, func.count(Employee.id).label("headcount"))
        .select_from(Employee)
        .join(Department, Employee.department_id == Department.id, isouter=True)
        .where(Employee.status != EmployeeStatus.INACTIVE.value)
        .group_by(dept_name)
        .order_by(func.count(Employee.id).desc())
    ).all()
    rows = [{"department_name": name, "headcount": count} for name, count in rows_raw]
    return columns, rows


def _headcount_movement(db: Session) -> tuple[list[ColumnMeta], list[dict[str, Any]]]:
    """Build the joiners-vs-leavers-by-month standard report, for the trailing 12 months."""
    columns = [
        ColumnMeta("month", "Month", "string"),
        ColumnMeta("joiners", "Joiners", "integer"),
        ColumnMeta("leavers", "Leavers", "integer"),
        ColumnMeta("net_change", "Net Change", "integer"),
    ]
    today = date.today()
    year, month = today.year, today.month
    periods: list[tuple[int, int]] = []
    for offset in range(11, -1, -1):
        y, m = year, month - offset
        while m <= 0:
            m += 12
            y -= 1
        periods.append((y, m))

    rows = []
    for y, m in periods:
        start = date(y, m, 1)
        end = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
        joiners = (
            db.scalar(
                select(func.count())
                .select_from(Employee)
                .where(Employee.join_date >= start, Employee.join_date < end)
            )
            or 0
        )
        leavers = (
            db.scalar(
                select(func.count())
                .select_from(Employee)
                .where(
                    Employee.exit_date.is_not(None),
                    Employee.exit_date >= start,
                    Employee.exit_date < end,
                )
            )
            or 0
        )
        rows.append(
            {
                "month": f"{y:04d}-{m:02d}",
                "joiners": joiners,
                "leavers": leavers,
                "net_change": joiners - leavers,
            }
        )
    return columns, rows


def _payroll_cost_summary(db: Session) -> tuple[list[ColumnMeta], list[dict[str, Any]]]:
    """Build the payroll cost summary standard report, one row per payroll run."""
    columns = [
        ColumnMeta("period", "Period", "string"),
        ColumnMeta("payroll_group", "Payroll Group", "string"),
        ColumnMeta("status", "Status", "string"),
        ColumnMeta("employee_count", "Employees", "integer"),
        ColumnMeta("total_gross", "Total Gross", "money"),
        ColumnMeta("total_deductions", "Total Deductions", "money"),
        ColumnMeta("total_net", "Total Net", "money"),
    ]
    rows_raw = db.execute(
        select(PayrollRun, PayrollGroup.name)
        .join(PayrollGroup, PayrollRun.payroll_group_id == PayrollGroup.id)
        .order_by(PayrollRun.period_year.desc(), PayrollRun.period_month.desc())
    ).all()
    rows = [
        {
            "period": run.period_label,
            "payroll_group": group_name,
            "status": run.status,
            "employee_count": run.employee_count,
            "total_gross": to_cents(run.total_gross),
            "total_deductions": to_cents(run.total_deductions),
            "total_net": to_cents(run.total_net),
        }
        for run, group_name in rows_raw
    ]
    return columns, rows


def _cpf_contribution_summary(
    db: Session,
) -> tuple[list[ColumnMeta], list[dict[str, Any]]]:
    """Build the CPF contribution summary standard report, one row per payroll run."""
    columns = [
        ColumnMeta("period", "Period", "string"),
        ColumnMeta("payroll_group", "Payroll Group", "string"),
        ColumnMeta("employee_count", "Employees", "integer"),
        ColumnMeta("total_cpf_employee", "Total CPF Employee", "money"),
        ColumnMeta("total_cpf_employer", "Total CPF Employer", "money"),
    ]
    rows_raw = db.execute(
        select(PayrollRun, PayrollGroup.name)
        .join(PayrollGroup, PayrollRun.payroll_group_id == PayrollGroup.id)
        .order_by(PayrollRun.period_year.desc(), PayrollRun.period_month.desc())
    ).all()
    rows = [
        {
            "period": run.period_label,
            "payroll_group": group_name,
            "employee_count": run.employee_count,
            "total_cpf_employee": to_cents(run.total_cpf_employee),
            "total_cpf_employer": to_cents(run.total_cpf_employer),
        }
        for run, group_name in rows_raw
    ]
    return columns, rows


def _leave_liability(db: Session) -> tuple[list[ColumnMeta], list[dict[str, Any]]]:
    """Build the leave liability standard report.

    Liability is an ESTIMATE only: outstanding days multiplied by a daily rate derived from
    basic salary over a 26-working-day month. This is a reporting convenience, not a
    statutory or payroll figure, so it does not read from ``statutory_config``.
    """
    columns = [
        ColumnMeta("staff_no", "Staff No", "string"),
        ColumnMeta("employee_name", "Employee", "string"),
        ColumnMeta("leave_type", "Leave Type", "string"),
        ColumnMeta("outstanding_days", "Outstanding Days", "decimal"),
        ColumnMeta("estimated_liability", "Estimated Liability (SGD)", "money"),
    ]
    rows_raw = db.execute(
        select(LeaveBalance, Employee, LeaveType.name)
        .join(Employee, LeaveBalance.employee_id == Employee.id)
        .join(LeaveType, LeaveBalance.leave_type_id == LeaveType.id)
        .where(Employee.status != EmployeeStatus.INACTIVE.value)
    ).all()
    rows = []
    for balance, employee, leave_type_name in rows_raw:
        outstanding = balance.entitled_days - balance.taken_days
        if outstanding <= 0:
            continue
        daily_rate = (
            employee.basic_salary / Decimal(26)
            if employee.basic_salary
            else Decimal("0")
        )
        liability = round_sgd(outstanding * daily_rate)
        rows.append(
            {
                "staff_no": employee.staff_no,
                "employee_name": employee.full_name,
                "leave_type": leave_type_name,
                "outstanding_days": float(outstanding),
                "estimated_liability": to_cents(liability),
            }
        )
    return columns, rows


def _claims_by_type(db: Session) -> tuple[list[ColumnMeta], list[dict[str, Any]]]:
    """Build the claims-by-type standard report."""
    columns = [
        ColumnMeta("claim_type", "Claim Type", "string"),
        ColumnMeta("claim_count", "Count", "integer"),
        ColumnMeta("total_amount", "Total Amount", "money"),
    ]
    rows_raw = db.execute(
        select(
            ClaimType.name,
            func.count(Claim.id),
            func.coalesce(func.sum(Claim.amount), 0),
        )
        .select_from(Claim)
        .join(ClaimType, Claim.claim_type_id == ClaimType.id)
        .group_by(ClaimType.name)
        .order_by(func.count(Claim.id).desc())
    ).all()
    rows = [
        {
            "claim_type": name,
            "claim_count": count,
            "total_amount": to_cents(round_sgd(Decimal(str(total)))),
        }
        for name, count, total in rows_raw
    ]
    return columns, rows


def _training_completion(db: Session) -> tuple[list[ColumnMeta], list[dict[str, Any]]]:
    """Build the training completion standard report."""
    columns = [
        ColumnMeta("course", "Course", "string"),
        ColumnMeta("enrolled", "Enrolled", "integer"),
        ColumnMeta("completed", "Completed", "integer"),
        ColumnMeta("completion_rate", "Completion Rate (%)", "decimal"),
    ]
    completed_flag = case(
        (TrainingEnrolment.status == EnrolmentStatus.COMPLETED.value, 1), else_=0
    )
    rows_raw = db.execute(
        select(
            TrainingCourse.name,
            func.count(TrainingEnrolment.id),
            func.coalesce(func.sum(completed_flag), 0),
        )
        .select_from(TrainingEnrolment)
        .join(TrainingCourse, TrainingEnrolment.training_course_id == TrainingCourse.id)
        .group_by(TrainingCourse.name)
        .order_by(TrainingCourse.name)
    ).all()
    rows = []
    for name, enrolled, completed in rows_raw:
        rate = round((completed / enrolled) * 100, 1) if enrolled else 0.0
        rows.append(
            {
                "course": name,
                "enrolled": enrolled,
                "completed": completed,
                "completion_rate": rate,
            }
        )
    return columns, rows


def _attendance_overtime_summary(
    db: Session,
) -> tuple[list[ColumnMeta], list[dict[str, Any]]]:
    """Build the attendance and overtime summary standard report, grouped by month."""
    columns = [
        ColumnMeta("month", "Month", "string"),
        ColumnMeta("total_worked_hours", "Worked Hours", "decimal"),
        ColumnMeta("total_late_minutes", "Late Minutes", "integer"),
        ColumnMeta("absences", "Absences", "integer"),
        ColumnMeta("overtime_hours", "Overtime Hours", "decimal"),
        ColumnMeta("overtime_amount", "Overtime Amount", "money"),
    ]
    buckets: dict[str, dict[str, Any]] = {}

    def _bucket(key: str) -> dict[str, Any]:
        return buckets.setdefault(
            key,
            {
                "total_worked_hours": Decimal("0"),
                "total_late_minutes": 0,
                "absences": 0,
                "overtime_hours": Decimal("0"),
                "overtime_amount": Decimal("0"),
            },
        )

    attendance_rows = db.execute(
        select(
            AttendanceRecord.work_date,
            AttendanceRecord.worked_hours,
            AttendanceRecord.late_minutes,
            AttendanceRecord.is_absent,
        )
    ).all()
    for work_date, worked_hours, late_minutes, is_absent in attendance_rows:
        bucket = _bucket(f"{work_date.year:04d}-{work_date.month:02d}")
        bucket["total_worked_hours"] += worked_hours or Decimal("0")
        bucket["total_late_minutes"] += late_minutes or 0
        if is_absent:
            bucket["absences"] += 1

    overtime_rows = db.execute(
        select(OvertimeRequest.work_date, OvertimeRequest.hours, OvertimeRequest.amount)
    ).all()
    for work_date, hours, amount in overtime_rows:
        bucket = _bucket(f"{work_date.year:04d}-{work_date.month:02d}")
        bucket["overtime_hours"] += hours or Decimal("0")
        bucket["overtime_amount"] += amount or Decimal("0")

    rows = []
    for key in sorted(buckets):
        bucket = buckets[key]
        rows.append(
            {
                "month": key,
                "total_worked_hours": float(bucket["total_worked_hours"]),
                "total_late_minutes": bucket["total_late_minutes"],
                "absences": bucket["absences"],
                "overtime_hours": float(bucket["overtime_hours"]),
                "overtime_amount": to_cents(round_sgd(bucket["overtime_amount"])),
            }
        )
    return columns, rows


#: The catalogue of pre-built standard reports.
STANDARD_REPORTS: dict[str, StandardReportSpec] = {
    "headcount_by_department": StandardReportSpec(
        key="headcount_by_department",
        name="Headcount by Department",
        description="Active headcount grouped by department.",
        allowed_roles=_HR_ROLES,
        builder=_headcount_by_department,
    ),
    "headcount_movement": StandardReportSpec(
        key="headcount_movement",
        name="Headcount Movement",
        description="Joiners and leavers by month over the trailing 12 months.",
        allowed_roles=_HR_ROLES,
        builder=_headcount_movement,
    ),
    "payroll_cost_summary": StandardReportSpec(
        key="payroll_cost_summary",
        name="Payroll Cost Summary",
        description="Gross, deductions and net pay by payroll run.",
        allowed_roles=_PAYROLL_ROLES,
        builder=_payroll_cost_summary,
    ),
    "cpf_contribution_summary": StandardReportSpec(
        key="cpf_contribution_summary",
        name="CPF Contribution Summary",
        description="Employee and employer CPF contributions by payroll run.",
        allowed_roles=_PAYROLL_ROLES,
        builder=_cpf_contribution_summary,
    ),
    "leave_liability": StandardReportSpec(
        key="leave_liability",
        name="Leave Liability",
        description="Outstanding leave days and their estimated monetary liability.",
        allowed_roles=_HR_ROLES,
        builder=_leave_liability,
    ),
    "claims_by_type": StandardReportSpec(
        key="claims_by_type",
        name="Claims by Type",
        description="Claim volume and value by claim type.",
        allowed_roles=_HR_ROLES,
        builder=_claims_by_type,
    ),
    "training_completion": StandardReportSpec(
        key="training_completion",
        name="Training Completion",
        description="Enrolment and completion rates by course.",
        allowed_roles=_HR_ROLES,
        builder=_training_completion,
    ),
    "attendance_overtime_summary": StandardReportSpec(
        key="attendance_overtime_summary",
        name="Attendance & Overtime Summary",
        description="Worked hours, lateness, absences and overtime by month.",
        allowed_roles=_HR_ROLES,
        builder=_attendance_overtime_summary,
    ),
}


def list_standard_reports(role: str | None = None) -> list[StandardReportSpec]:
    """List the standard report catalogue, optionally filtered by role.

    Args:
        role: When given, only reports readable by this role are returned.

    Returns:
        The matching standard report specifications.
    """
    specs = list(STANDARD_REPORTS.values())
    if role is not None:
        specs = [spec for spec in specs if role in spec.allowed_roles]
    return specs


def run_standard_report(db: Session, key: str, role: str) -> ReportResult:
    """Run a standard report by its catalogue key.

    Args:
        db: The request database session.
        key: The standard report's catalogue key.
        role: The caller's role value.

    Returns:
        The report result, capped at :data:`MAX_ROWS` rows.

    Raises:
        UnknownEntityError: If ``key`` is not in the catalogue.
        ForbiddenEntityError: If ``role`` may not read this report.
    """
    spec = STANDARD_REPORTS.get(key)
    if spec is None:
        raise UnknownEntityError(f"Unknown standard report '{key}'")
    if role not in spec.allowed_roles:
        raise ForbiddenEntityError(f"Role '{role}' may not read report '{key}'")

    columns, rows = spec.builder(db)
    truncated = len(rows) > MAX_ROWS
    if truncated:
        rows = rows[:MAX_ROWS]
    return ReportResult(
        columns=columns, rows=rows, total=len(rows), truncated=truncated
    )


def dashboard_stats(db: Session) -> dict[str, int]:
    """Compute the Dashboard page's stat tiles in one pass.

    Args:
        db: The request database session.

    Returns:
        A mapping matching :class:`app.schemas.reports.DashboardStats`.
    """
    headcount = (
        db.scalar(
            select(func.count())
            .select_from(Employee)
            .where(Employee.status != EmployeeStatus.INACTIVE.value)
        )
        or 0
    )
    on_probation = (
        db.scalar(
            select(func.count())
            .select_from(Employee)
            .where(Employee.status == EmployeeStatus.PROBATION.value)
        )
        or 0
    )
    pending_leave = (
        db.scalar(
            select(func.count())
            .select_from(LeaveRequest)
            .where(LeaveRequest.status == LeaveRequestStatus.PENDING.value)
        )
        or 0
    )
    pending_claims = (
        db.scalar(
            select(func.count())
            .select_from(Claim)
            .where(Claim.status == ClaimStatus.PENDING.value)
        )
        or 0
    )
    open_vacancies = (
        db.scalar(
            select(func.count())
            .select_from(Vacancy)
            .where(Vacancy.status == VacancyStatus.PUBLISHED.value)
        )
        or 0
    )
    expiring_items = len(upcoming_items(db, date.today(), 30))

    return {
        "headcount": headcount,
        "on_probation": on_probation,
        "pending_leave": pending_leave,
        "pending_claims": pending_claims,
        "open_vacancies": open_vacancies,
        "expiring_items": expiring_items,
    }

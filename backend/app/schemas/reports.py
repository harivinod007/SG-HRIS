"""Ad-hoc and standard reporting schemas.

The ad-hoc query surface (:class:`AdhocRequest`) is deliberately narrow: it can only name
fields, filters and operators that exist in ``app.services.report_builder``'s whitelisted
registry. It can never express arbitrary SQL.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

#: The only filter operators an ad-hoc query may use.
FilterOperator = Literal[
    "eq", "ne", "gt", "gte", "lt", "lte", "contains", "in", "between", "is_null"
]


class AdhocFilter(BaseModel):
    """One filter clause in an ad-hoc report request.

    Attributes:
        field: The entity field to filter on. Must be a filterable field in the registry.
        operator: The comparison operator.
        value: The comparison value. Used by every operator except ``is_null``. For ``in``,
            a list of candidate values. For ``between``, a two-element ``[low, high]`` list.
    """

    field: str = Field(min_length=1)
    operator: FilterOperator
    value: Any = None


class AdhocRequest(BaseModel):
    """An ad-hoc report request, built entirely from the whitelisted registry.

    Attributes:
        entity: The registry entity key, e.g. ``"employees"``.
        fields: The columns to select. Must all be selectable fields on the entity.
        filters: Filter clauses, ANDed together.
        group_by: Optional field names to group by. When set, the response rows carry the
            grouped fields plus a ``count`` aggregate instead of the raw ``fields``.
        sort: Optional sort keys, each a field name optionally prefixed with ``-`` for
            descending, e.g. ``["-created_at"]``.
    """

    entity: str = Field(min_length=1)
    fields: list[str] = Field(default_factory=list)
    filters: list[AdhocFilter] = Field(default_factory=list)
    group_by: list[str] | None = None
    sort: list[str] | None = None


class AdhocResponse(BaseModel):
    """The result of running an ad-hoc or standard report.

    Attributes:
        rows: The result rows, each a field-name-to-value mapping.
        total: The number of rows returned (post-cap).
        truncated: True when the underlying result set exceeded the 10,000-row cap and was
            cut down to it.
    """

    rows: list[dict[str, Any]]
    total: int
    truncated: bool = False


class FieldSchema(BaseModel):
    """One field exposed by a registry entity, as described to the ReportBuilder UI."""

    name: str
    label: str
    type: str
    selectable: bool
    filterable: bool
    operators: list[str] = Field(default_factory=list)


class EntitySchema(BaseModel):
    """One whitelisted entity, as described to the ReportBuilder UI."""

    key: str
    label: str
    fields: list[FieldSchema]


class ReportSchemaResponse(BaseModel):
    """The full registry the ReportBuilder UI renders its field pickers from."""

    entities: list[EntitySchema]


class StandardReportInfo(BaseModel):
    """One entry in the catalogue of standard reports."""

    key: str
    name: str
    description: str


class DashboardStats(BaseModel):
    """The Dashboard page's stat tiles, in one call.

    Attributes:
        headcount: Employees who are not INACTIVE.
        on_probation: Employees currently on probation.
        pending_leave: Leave requests awaiting a decision.
        pending_claims: Claims awaiting a decision.
        open_vacancies: Published vacancies not yet closed.
        expiring_items: Items due or overdue within the default 30-day workflow horizon.
    """

    headcount: int
    on_probation: int
    pending_leave: int
    pending_claims: int
    open_vacancies: int
    expiring_items: int

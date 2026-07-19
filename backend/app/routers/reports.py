"""Reporting routes.

Exposes the whitelisted ReportBuilder registry, ad-hoc queries built only from it, the
standard report catalogue and the Dashboard's stat tiles. Every report endpoint and
``/adhoc`` accepts ``?format=xlsx`` for a streaming XLSX download instead of JSON.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import Response

from app.deps import AnyUser, DbSession, HrUser
from app.schemas.reports import (
    AdhocRequest,
    AdhocResponse,
    DashboardStats,
    EntitySchema,
    FieldSchema,
    ReportSchemaResponse,
    StandardReportInfo,
)
from app.services import report_builder
from app.services.excel_export import build_xlsx

router = APIRouter(prefix="/reports", tags=["reports"])

#: The two response formats every report endpoint supports.
ReportFormat = Literal["json", "xlsx"]

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _entity_schema(entity: report_builder.EntitySpec) -> EntitySchema:
    """Convert a registry entity into the schema the ReportBuilder UI consumes.

    Args:
        entity: The registry entity.

    Returns:
        The entity's UI-facing schema.
    """
    return EntitySchema(
        key=entity.key,
        label=entity.label,
        fields=[
            FieldSchema(
                name=spec.name,
                label=spec.label,
                type=spec.type_,
                selectable=spec.selectable,
                filterable=spec.filterable,
                operators=list(spec.operators),
            )
            for spec in entity.fields.values()
        ],
    )


def _as_response(
    result: report_builder.ReportResult, fmt: str, filename_stem: str
) -> AdhocResponse | Response:
    """Render a report result as either a JSON body or a streaming XLSX download.

    Args:
        result: The report result to render.
        fmt: ``"json"`` or ``"xlsx"``.
        filename_stem: The download filename, without extension, when ``fmt`` is ``"xlsx"``.

    Returns:
        An :class:`AdhocResponse` for JSON, or a raw XLSX :class:`Response` otherwise. An
        empty result set still yields a valid (header-only) workbook, never a 500.
    """
    if fmt == "xlsx":
        columns = [(col.name, col.label) for col in result.columns]
        money_columns = [col.name for col in result.columns if col.type == "money"]
        content = build_xlsx(
            result.rows, columns, money_columns, sheet_title=filename_stem[:31]
        )
        headers = {
            "Content-Disposition": f'attachment; filename="{filename_stem}.xlsx"'
        }
        return Response(content=content, media_type=XLSX_MEDIA_TYPE, headers=headers)
    return AdhocResponse(
        rows=result.rows, total=result.total, truncated=result.truncated
    )


def _raise_for_report_error(exc: report_builder.ReportBuilderError) -> None:
    """Translate a report-builder validation failure into the matching HTTP error.

    Args:
        exc: The validation failure raised by ``app.services.report_builder``.

    Raises:
        HTTPException: 403 for a role the entity/report forbids, 422 for anything else —
            unknown entity, field, filter field or operator — always naming the offender via
            ``str(exc)``.
    """
    if isinstance(exc, report_builder.ForbiddenEntityError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
    ) from exc


@router.get("/schema", response_model=ReportSchemaResponse)
def get_schema(viewer: HrUser) -> ReportSchemaResponse:
    """Return the whitelisted registry the ReportBuilder UI renders its field pickers from.

    Args:
        viewer: The authenticated HR user. Only entities readable by their role are listed.

    Returns:
        The readable entities and their fields.
    """
    entities = report_builder.describe_registry(viewer.role)
    return ReportSchemaResponse(
        entities=[_entity_schema(entity) for entity in entities]
    )


@router.post("/adhoc", response_model=None)
def run_adhoc_report(
    payload: AdhocRequest,
    db: DbSession,
    viewer: HrUser,
    format: Annotated[ReportFormat, Query()] = "json",
) -> AdhocResponse | Response:
    """Run an ad-hoc report built entirely from the whitelisted registry.

    Args:
        payload: The entity, fields, filters, grouping and sort to run.
        db: The request database session.
        viewer: The authenticated HR user.
        format: ``"json"`` (default) or ``"xlsx"`` for a streaming download.

    Returns:
        The result rows (capped at 10,000, with ``truncated`` set when the cap was hit), or
        an XLSX download.

    Raises:
        HTTPException: 403 when the viewer's role may not read the requested entity; 422
            naming the offending entity, field, filter field or operator otherwise — this is
            the SQL-injection guard, so nothing outside the registry can ever be expressed.
    """
    try:
        result = report_builder.run_adhoc(
            db,
            viewer.role,
            payload.entity,
            payload.fields,
            [filter_.model_dump() for filter_ in payload.filters],
            payload.group_by,
            payload.sort,
        )
    except report_builder.ReportBuilderError as exc:
        _raise_for_report_error(exc)
        raise  # pragma: no cover - _raise_for_report_error always raises

    return _as_response(result, format, f"{payload.entity}_report")


@router.get("/standard", response_model=list[StandardReportInfo])
def list_standard(viewer: HrUser) -> list[StandardReportInfo]:
    """List the standard reports readable by the caller's role.

    Args:
        viewer: The authenticated HR user.

    Returns:
        The available standard report catalogue entries.
    """
    specs = report_builder.list_standard_reports(viewer.role)
    return [
        StandardReportInfo(key=spec.key, name=spec.name, description=spec.description)
        for spec in specs
    ]


@router.get("/standard/{key}", response_model=None)
def get_standard(
    key: str,
    db: DbSession,
    viewer: HrUser,
    format: Annotated[ReportFormat, Query()] = "json",
) -> AdhocResponse | Response:
    """Run one standard report by its catalogue key.

    Args:
        key: The standard report's catalogue key, e.g. ``"headcount_by_department"``.
        db: The request database session.
        viewer: The authenticated HR user.
        format: ``"json"`` (default) or ``"xlsx"`` for a streaming download.

    Returns:
        The result rows, or an XLSX download.

    Raises:
        HTTPException: 404 naming an unknown report key; 403 when the viewer's role may not
            read this report.
    """
    try:
        result = report_builder.run_standard_report(db, key, viewer.role)
    except report_builder.UnknownEntityError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except report_builder.ForbiddenEntityError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc

    return _as_response(result, format, key)


@router.get("/dashboard", response_model=DashboardStats)
def get_dashboard(db: DbSession, _viewer: AnyUser) -> DashboardStats:
    """Return the Dashboard page's stat tiles in one call.

    Args:
        db: The request database session.
        _viewer: The authenticated user; every role may view the dashboard.

    Returns:
        Headcount, on-probation, pending-leave, pending-claims, open-vacancy and
        expiring-item counts.
    """
    return DashboardStats(**report_builder.dashboard_stats(db))

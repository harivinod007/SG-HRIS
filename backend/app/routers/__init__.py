"""Router package — the API integration barrier.

SINGLE WRITER (docs/CONTRACT.md §10). ``ALL_ROUTERS`` is the one place routers are
collected; ``main.py`` mounts exactly this list under the ``/api`` prefix. A feature
builder adds its router module but does NOT edit this file — every addition is applied
here in a single pass, so the mount point can never become a concurrent-write conflict.

Order is presentational only: it determines the tag order in the generated OpenAPI
document and therefore the section order at ``/docs``.
"""

from fastapi import APIRouter

from app.routers import (
    admin,
    attendance,
    auth,
    claims,
    departments,
    employees,
    leave,
    lifecycle,
    payroll,
    performance,
    recruitment,
    reports,
    training,
    workflow,
)

ALL_ROUTERS: list[APIRouter] = [
    auth.router,
    employees.router,
    departments.router,
    payroll.router,
    attendance.router,
    leave.router,
    claims.router,
    claims.benefits_router,
    performance.router,
    lifecycle.router,
    lifecycle.assets_router,
    recruitment.router,
    training.router,
    workflow.router,
    reports.router,
    admin.router,
]

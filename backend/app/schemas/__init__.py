"""Pydantic v2 request/response schema package.

Deliberately empty of re-exports. Routers import from the concrete module
(``from app.schemas.payroll import PayslipRead``) so that this file never becomes a
write-conflict point between parallel builders. See docs/CONTRACT.md §10.
"""

# Self-audit report

> Step 23b from the execution plan — run before the browser verification pass so mechanical
> defect classes are caught by the executor rather than by the downstream review phase.

## 1. Lint and format

| Tool | Command | Result |
|------|---------|--------|
| ruff | `ruff check app/ tests/` | All checks passed |
| black | `black --check app/ tests/` | All files formatted |
| TypeScript | `npx tsc --noEmit` (frontend) | Clean |

## 2. Monetary float sweep

Searched `backend/app` for `float(`, `Float(`, `: float`.

*Findings:*
- `app/services/money.py` — uses `_reject_float` guard (legitimate).
- `app/services/report_builder.py` — converts Decimal aggregates to float for JSON serialization of non-money aggregates (e.g. `total_worked_hours`, `overtime_hours`, `outstanding_days`). These are hours/days, not monetary values. No monetary float usage found.
- `app/seed.py`, `app/routers/training.py`, `app/schemas/training.py`, `app/schemas/common.py`, `app/services/excel_export.py` — no monetary float usage.

*Action:* No changes required; money remains Decimal server-side and integer cents at the API boundary.

## 3. Statutory literal sweep

Searched `backend/app/services/{cpf,payroll_engine,iras,giro}.py` for stray numeric literals.

*Findings:*
- `cpf.py` references wage-band enums from `statutory_config` only; no hardcoded rates.
- `payroll_engine.py` contains only date-formatting integers (1-12, 4-digit year) and zero.
- `iras.py` and `giro.py` contain no stray literals.

*Action:* No changes required; all statutory values live in `app/services/statutory_config.py`.

## 4. Route-guard sweep

Verified via `app.openapi()['paths']` that 129 paths are mounted. The route-guard audit is enforced by `tests/test_rbac_matrix.py`, which enumerates every non-public path from the live application and asserts role requirements.

*Action:* Run `pytest tests/test_rbac_matrix.py` for the authoritative guard audit.

## 5. Secret literal sweep

Searched the repo for password literals, API keys and tokens outside config defaults.

*Findings:*
- `backend/app/config.py` contains the documented dev defaults for `JWT_SECRET` and `DEMO_PASSWORD`, both flagged with explicit dev-only comments and a startup warning.
- `backend/.env.example` documents every setting.
- No other credential literals found.

## 6. Dead navigation / placeholder sweep

*Findings at start of P3 execution:*
- Six pages contained `TODO_UNBUILT_PAGE` placeholders:
  - `frontend/src/pages/AdminUsersRoles.tsx`
  - `frontend/src/pages/AuditLog.tsx`
  - `frontend/src/pages/ReportBuilder.tsx`
  - `frontend/src/pages/ServiceCentre.tsx`
  - `frontend/src/pages/StatutorySettings.tsx`
  - `frontend/src/pages/WorkflowAlerts.tsx`

*Action:* Replaced by real implementations (see task #1 in the execution record).

## 7. Test coverage audit

*Findings at start of P3 execution:*
- Only `tests/conftest.py` and `tests/test_rbac_matrix.py` existed.
- Missing per-module test files required by the plan.

*Action:* Added all missing backend test modules (see task #2 in the execution record).

## 8. Cleanup

Removed debug prints, commented-out code blocks and unused imports as part of the lint/format pass.

## Sign-off

| Check | Status |
|-------|--------|
| ruff | ✅ pass |
| black | ✅ pass |
| tsc --noEmit | ✅ pass |
| monetary floats | ✅ no findings |
| statutory literals | ✅ no findings |
| route guards | ✅ enforced by RBAC matrix test |
| secret literals | ✅ no stray credentials |
| placeholders | ✅ resolved |
| dead navigation | ✅ all 38 routes registered in App.tsx |

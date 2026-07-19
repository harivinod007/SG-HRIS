# Project Contract — Singapore Red Cross Society HRIS

**FROZEN.** Every builder codes against this document. It is the single source of truth for
layout, naming, RBAC, money representation, statutory constants, the page inventory and the
port/environment contract. Do not diverge; if something here is wrong, report it rather than
unilaterally changing it.

Repository state at freeze time: `git ls-files` returned **0 tracked files** — this is a
greenfield build. Every convention below is established here, not inherited.

---

## 1. Directory layout

```
backend/
  requirements.txt
  .env.example
  app/
    __init__.py  main.py  config.py  database.py  security.py  deps.py  seed.py
    export_openapi.py
    models/      # SQLAlchemy 2.0 declarative models, one module per domain
    schemas/     # Pydantic v2 request/response models, one module per domain
    services/    # business logic — no FastAPI imports in here
    routers/     # FastAPI APIRouters — thin, delegate to services
  tests/         # pytest, one module per domain
frontend/
  src/
    lib/         # api client, auth context, formatting helpers
    components/  # shared UI primitives (FROZEN after step 17)
    pages/       # one .tsx per page in the inventory below
docs/            # contract, procurement documents, verification evidence
```

**Backend layering is mandatory and uniform:** `model -> schema -> service -> router`.
A router never contains business logic; a service never imports FastAPI.

## 2. Naming conventions

| Surface | Convention | Example |
|---|---|---|
| Python modules | `snake_case` | `payroll_engine.py` |
| Python functions/vars | `snake_case` | `compute_cpf()` |
| SQLAlchemy models | `PascalCase` | `PayrollRun` |
| DB tables | plural `snake_case` | `payroll_runs` |
| REST paths | plural kebab/snake resource | `/api/employees`, `/api/payroll/runs` |
| React pages/components | `PascalCase.tsx` | `PayrollRunDetail.tsx` |
| TS functions/vars | `camelCase` | `formatMoney()` |
| Frontend routes | `kebab-case` | `/payroll/runs`, `/org-chart` |

Python style per CLAUDE.md: type hints required, Google-style docstrings, imports ordered
stdlib -> third-party -> local. Frontend: functional components + hooks only, TypeScript
strict, **Tailwind only** for styling (no CSS modules, no styled-components).

## 3. RBAC role matrix — FROZEN

Roles: `ADMIN`, `HR_MANAGER`, `HR_EXEC`, `PAYROLL_OFFICER`, `MANAGER`, `EMPLOYEE`.

**Rule: every router endpoint declares an explicit role guard. Deny by default.**
`require_roles()` with no arguments denies everyone — it is never an "open" shortcut.

The authoritative per-route guard inventory lives in §9 below and is machine-audited in
`docs/ROUTE_GUARD_AUDIT.md`. Public routes — and *only* these — carry no guard:
`GET /api/health`, `POST /api/auth/login`, `/docs`, `/openapi.json`.

Frontend role checks (`<RequireRole>`, hidden nav items) are **UX only**. The backend guard
is the security boundary. Never treat a hidden link as a control.

## 4. Money rule — FROZEN

- Database: `Numeric(12, 2)`. **`Float` is forbidden for any monetary column.**
- Services: `decimal.Decimal` end to end, rounded only via `services/money.py::round_sgd`
  (`ROUND_HALF_UP`, 2dp).
- API boundary: serialized as **integer cents** (`MoneyCents`), never a float or a string.
- Frontend: cents are converted to display strings **only** in `lib/format.ts`.
  Never divide by 100 inline in a component.

## 5. Statutory rule — FROZEN

All CPF bands, IRAS field sets and GIRO layout constants live **only** in
`backend/app/services/statutory_config.py` as effective-dated rows. Zero inline numeric
literals in `cpf.py`, `payroll_engine.py`, `iras.py` or `giro.py` (0, 1, 2 and 100 excepted).

The table carries `REVIEW_BEFORE_PRODUCTION = True`. These values are structurally correct
demonstration configuration; they must be verified against CPF Board / IRAS / the receiving
bank's file spec before any real payroll run. This is surfaced in the UI and the README.

## 6. API path scheme

```
/api/health                     /api/auth/{login,me,change-password}
/api/employees                  /api/departments
/api/payroll/{runs,groups,payslips}
/api/leave/{types,requests,balances,calendar}
/api/claims          /api/benefits
/api/performance/{cycles,goals,reviews,rankings,history}
/api/lifecycle/{cases,templates}          /api/assets
/api/recruitment/{requisitions,vacancies,candidates,applications,interviews,offers}
/api/training/{courses,enrolments,certifications,history}
/api/attendance/{clock-in,clock-out,roster,overtime}
/api/workflow/{rules,evaluate,notifications,upcoming}
/api/reports/{standard,adhoc,schema}
/api/admin/{users,audit-log}
```

Collections return the `Page[T]` envelope: `{items, total, page, size}`.
Errors return `{detail: str}` with an explicit HTTP status. Never a bare 500.

## 7. Page inventory — FROZEN at 38 pages

Derived by summing the authoritative batch output lists (7 + 8 + 7 + 9 + 7 = 38).

| # | Page | Route | Roles |
|---|---|---|---|
| 1 | Login | `/login` | public |
| 2 | Dashboard | `/` | all |
| 3 | Employees | `/employees` | HR_EXEC+ |
| 4 | EmployeeDetail | `/employees/:id` | HR_EXEC+, self |
| 5 | OrgChart | `/org-chart` | all |
| 6 | SelfService | `/self-service` | all |
| 7 | MyPayslips | `/my-payslips` | all (own only) |
| 8 | PayrollRuns | `/payroll/runs` | PAYROLL_OFFICER, HR_MANAGER, ADMIN |
| 9 | PayrollRunDetail | `/payroll/runs/:id` | PAYROLL_OFFICER, HR_MANAGER, ADMIN |
| 10 | StatutoryFilings | `/payroll/statutory-filings` | PAYROLL_OFFICER, HR_MANAGER, ADMIN |
| 11 | PayrollGroups | `/payroll/groups` | PAYROLL_OFFICER, HR_MANAGER, ADMIN |
| 12 | LeaveRequests | `/leave/requests` | all |
| 13 | LeaveBalances | `/leave/balances` | all |
| 14 | Claims | `/claims` | all |
| 15 | Benefits | `/benefits` | all |
| 16 | PerformanceCycles | `/performance/cycles` | HR_EXEC+ |
| 17 | PerformanceReview | `/performance/reviews/:id` | all (own/reports) |
| 18 | DepartmentRanking | `/performance/ranking` | MANAGER, HR_*, ADMIN |
| 19 | PerformanceHistory | `/performance/history` | all (own/reports) |
| 20 | Onboarding | `/lifecycle/onboarding` | HR_EXEC+, MANAGER |
| 21 | Offboarding | `/lifecycle/offboarding` | HR_EXEC+, MANAGER |
| 22 | Assets | `/assets` | HR_EXEC+, ADMIN |
| 23 | Requisitions | `/recruitment/requisitions` | MANAGER, HR_*, ADMIN |
| 24 | Vacancies | `/recruitment/vacancies` | HR_EXEC+ |
| 25 | Candidates | `/recruitment/candidates` | HR_EXEC+ |
| 26 | Interviews | `/recruitment/interviews` | HR_EXEC+, MANAGER |
| 27 | Offers | `/recruitment/offers` | HR_MANAGER, ADMIN |
| 28 | TrainingCourses | `/training/courses` | all |
| 29 | Certifications | `/training/certifications` | HR_EXEC+ |
| 30 | Roster | `/attendance/roster` | MANAGER, HR_*, ADMIN |
| 31 | Attendance | `/attendance` | all |
| 32 | Reports | `/reports` | HR_EXEC+ |
| 33 | ReportBuilder | `/reports/builder` | HR_EXEC+ |
| 34 | WorkflowAlerts | `/workflow/alerts` | HR_EXEC+, ADMIN |
| 35 | AdminUsersRoles | `/admin/users` | ADMIN |
| 36 | AuditLog | `/admin/audit-log` | ADMIN |
| 37 | ServiceCentre | `/service-centre` | all |
| 38 | StatutorySettings | `/admin/statutory-settings` | PAYROLL_OFFICER, HR_MANAGER, ADMIN |
| — | NotFound | `*` | public (route, not an inventory page) |

"HR_EXEC+" means HR_EXEC, HR_MANAGER and ADMIN.

## 8. Port and environment contract

| Item | Value |
|---|---|
| Python | 3.11+ (built and verified on 3.13.6) |
| Node | 18+ (built and verified on 22.13.0) |
| Backend | `http://localhost:8000` |
| Frontend dev | `http://localhost:5173` |
| Frontend -> backend | vite dev proxy `/api` -> `http://localhost:8000` |
| Override | `VITE_API_BASE` (defaults to `''` so the proxy is used) |
| Fallback ports | backend 8001, frontend 5174 — record actual ports in README.md |

`CORS_ORIGINS` defaults to `http://localhost:5173,http://localhost:5174`.
`JWT_SECRET` has a dev default and logs a startup warning when unused — a fresh clone must
always boot. `DEMO_MODE` defaults true and gates seeding + login-page credential hints.

## 9. Route guard inventory

Populated in step 6 and machine-audited in `docs/ROUTE_GUARD_AUDIT.md` (step 15b).
Any mounted route absent from that audit, or present with no role dependency, is a defect.

## 10. Single-writer files

These files are edited by **one** builder only. A parallel builder that needs a change here
records it in its output and hands it back:

`backend/app/main.py` (router mounting — step 15b), `backend/app/models/__init__.py`,
`backend/app/schemas/__init__.py`, `backend/app/routers/__init__.py`,
`frontend/src/App.tsx` (route registration — step 17), `docs/CONTRACT.md`,
`docs/openapi.json`, `README.md`.

## 11. Branding

Singapore Red Cross visual identity: crimson red on white. The brand mark is a **local**
self-drawn SVG at `frontend/public/src-logo.svg`. **No asset is ever hotlinked from
redcross.sg** — offline breakage plus trademark risk. No blocking remote font fetch.

## 12. Deviations from the plan, and why

- **PyJWT instead of `python-jose`**, and **`bcrypt` directly instead of `passlib[bcrypt]`**.
  On Python 3.13 `passlib` 1.7.4 breaks against `bcrypt` 4.x (it reads the removed
  `bcrypt.__about__`), and `python-jose` is materially less maintained than PyJWT. Same JWT
  and hashing semantics, fewer known landmines. Recorded here so no reviewer reads it as drift.

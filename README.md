# Singapore Red Cross Society — HRIS

A Human Resource Information System covering the full employee lifecycle for the Singapore
Red Cross Society: employee master data, Singapore-statutory payroll (CPF, IRAS, GIRO),
leave, claims and benefits, performance management, on/offboarding, recruitment, learning
and certification tracking, and time and attendance — delivered as a browsable web
application with role-based self-service.

> ### ⚠️ Statutory values require review before production use
>
> CPF contribution rates, wage ceilings, IRAS IR8A/IR21 field sets and the GIRO file layout
> ship as **structurally correct, effective-dated configuration** in
> `backend/app/services/statutory_config.py`, flagged `REVIEW_BEFORE_PRODUCTION = True`.
> They are **not** certified against the authorities' current published tables. Verify every
> value against CPF Board, IRAS and the receiving bank's file specification before running a
> single live payroll. This caveat is surfaced in the application on the Statutory Settings
> page, not buried here.

> ### All demonstration data is synthetic
>
> NRIC/FIN values are generated in a deliberately non-real format (`S9` + sequence + a `Z`
> suffix that no genuine identifier uses). Names, salaries and bank details are invented.
> No real personal identifiers are present.

---

## Architecture

| Layer | Technology |
|---|---|
| Backend | FastAPI, SQLAlchemy 2.0, Pydantic v2, SQLite (dev) |
| Frontend | React 18, Vite, TypeScript (strict), Tailwind CSS, React Router |
| Auth | JWT bearer tokens (PyJWT), bcrypt password hashing |
| Reporting | openpyxl for Excel export; a whitelisted ad-hoc report registry |

Backend layering is uniform across all eleven feature modules:
`model → schema → service → router`. A router holds no business logic; a service imports no
FastAPI. Conventions are frozen in [`docs/CONTRACT.md`](docs/CONTRACT.md).

```
backend/app/
  models/     SQLAlchemy models (49 tables)
  schemas/    Pydantic request/response contracts
  services/   business logic — payroll engine, CPF, GIRO, alerts, reports
  routers/    FastAPI routers, one per module
frontend/src/
  components/ frozen shared UI primitives
  lib/        API client, auth context, formatting
  pages/      38 pages
docs/         contract, procurement documents, verification evidence
```

## Running the system

Requires **Python 3.11+** and **Node 18+** (built and verified on Python 3.13.6 / Node 22.13.0).

### Backend — http://localhost:8000

```bash
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Windows
# source .venv/bin/activate && pip install -r requirements.txt   # macOS/Linux

.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
```

On first boot the schema is created and the demonstration dataset is seeded automatically.
Seeding is idempotent — restarting never duplicates rows.

Interactive API docs: <http://localhost:8000/docs>
Health probe: <http://localhost:8000/api/health>

### Frontend — http://localhost:5173

```bash
cd frontend
npm install
npm run dev
```

The vite dev server proxies `/api` to `http://localhost:8000`, so the browser sees a single
origin and no CORS preflight occurs in development.

If a port is occupied, use 8001 / 5174 — set `VITE_PROXY_TARGET` to match the backend port,
and add the frontend origin to `CORS_ORIGINS`. See
[`frontend/ENVIRONMENT.md`](frontend/ENVIRONMENT.md) for the full frontend settings
reference, including `VITE_API_BASE` for a built preview against a remote backend.

### Configuration

Every setting has a working development default, so a fresh clone boots with no `.env` at
all. See [`backend/ENVIRONMENT.md`](backend/ENVIRONMENT.md) for the full reference and the
production checklist.

## Demonstration accounts

Seeded only when `DEMO_MODE=true` (the default). The login page shows these hints only when
the **backend** reports demo mode on, so a stale frontend build cannot leak them.

| Role | Email | Sees |
|---|---|---|
| Administrator | `admin@redcross.sg` | Everything, including users and the audit trail |
| HR Manager | `hr.manager@redcross.sg` | All HR modules including salary |
| HR Executive | `hr.exec@redcross.sg` | Day-to-day HR, no salary visibility |
| Payroll Officer | `payroll@redcross.sg` | Payroll runs, CPF, IRAS and GIRO files |
| Manager | `manager@redcross.sg` | Team approvals, rostering, reviews |
| Employee | `employee@redcross.sg` | Self-service only |

Password: the value of `DEMO_PASSWORD` (default `Password123!`).

**Set `DEMO_MODE=false` for any real deployment.** No demo accounts are then seeded, no
credential hints are shown, and a single bootstrap administrator is created using a password
supplied from the environment.

## Security model

- **Every** endpoint declares an explicit role guard. `require_roles()` denies by default —
  calling it with no roles rejects everyone, so an omitted role list fails closed.
- Six roles: `ADMIN`, `HR_MANAGER`, `HR_EXEC`, `PAYROLL_OFFICER`, `MANAGER`, `EMPLOYEE`.
- NRIC/FIN is masked (`S****567A`) for every role except `ADMIN`, `HR_MANAGER` and
  `PAYROLL_OFFICER`. Salary fields are omitted entirely from the non-privileged response
  shape rather than hidden client-side.
- Frontend role checks decide only what is *shown*. The backend guard is the security
  boundary; a hidden nav link protects nothing.
- Employees are never hard-deleted — `DELETE` returns 405 and points at deactivation, so
  payroll, leave and attendance history can never orphan.
- Audit rows are written by explicit calls at mutation sites, with credential-like fields
  redacted. A blanket middleware was rejected because it would have captured login bodies.

## Money handling

`Decimal` in services, `Numeric(12,2)` in the database, **integer cents** on the API
boundary. `float` is rejected at every boundary — binary floating point cannot represent a
cent exactly, and a cent of drift per payslip compounds into a reconciliation failure.
`frontend/src/lib/format.ts` is the only place cents become a display string.

## Testing

```bash
cd backend
.venv/Scripts/python -m pytest -q
```

`tests/test_rbac_matrix.py` enumerates routes from the **live application** and asserts that
every non-public route rejects an unauthenticated caller and refuses an under-privileged
one. A newly added unguarded route therefore fails the suite rather than shipping.

## Procurement response documents

Sections 7, 8 and 9 of the specification are written deliverables, not runtime features.
They are also rendered read-only in the application on the Service Centre page.

| Document | Answers |
|---|---|
| [Implementation plan](docs/IMPLEMENTATION_PLAN.md) | Timeline, training, RACI, assumptions and limitations |
| [Data migration](docs/DATA_MIGRATION.md) | Migration scope, historical-data limitations, parallel payroll run |
| [Support model & SLA](docs/SUPPORT_MODEL_SLA.md) | Support tiers, payroll SLAs, escalation, account management |
| [Licensing](docs/LICENSING.md) | Subscription tiers, bundling, TCO |

Engineering references: [contract](docs/CONTRACT.md) ·
[route guard audit](docs/ROUTE_GUARD_AUDIT.md) · [self-audit](docs/SELF_AUDIT.md) ·
[verification evidence](docs/VERIFICATION.md)

## Known limitations

Stated plainly rather than left for the reader to discover:

- Statutory rates are configuration pending review (above).
- SQLite with `create_all` rather than Alembic migrations. The code uses no SQLite-specific
  SQL, so PostgreSQL is a `DATABASE_URL` change.
- Employee self-service is a **responsive web** application verified at a 375px viewport,
  not a native mobile app.
- Alert evaluation is an on-demand sweep endpoint plus a "Run now" UI action rather than a
  background scheduler, so the behaviour is directly testable. The scheduler hook point is
  documented in the implementation plan.
- Document upload registers metadata; binary storage would be wired to object storage in a
  production deployment.

# Implementation Plan

This document answers Section 7 of the Singapore Red Cross Society (SRCS) specification —
implementation approach, timeline, training and roll-out — and is written for the SRCS HR
Director and procurement committee, not for engineers. It covers the phased timeline,
training plan, responsibilities (RACI), key milestones and client dependencies, and closes
with an honest statement of what this delivered build is and is not, so expectations are
set correctly before contract signature. It should be read alongside
[`DATA_MIGRATION.md`](./DATA_MIGRATION.md) (migration and parallel-run detail),
[`SUPPORT_MODEL_SLA.md`](./SUPPORT_MODEL_SLA.md) (support from go-live onward) and
[`LICENSING.md`](./LICENSING.md) (commercial terms). All dates are Singapore Time (SGT);
all figures are in Singapore Dollars (SGD).

## 1. Phased timeline

Total duration: **22 weeks** from kick-off to end of hypercare, for an organisation of
45–200 staff across 8 departments. This is a plan, not a fixed-price fait accompli — actual
week counts are confirmed at the end of Discovery once SRCS's specific configuration and
data condition are known.

| Phase | Weeks | Description |
|---|---|---|
| 1. Discovery | 1–2 | Confirm org structure, departments, roles, payroll groups, leave types, statutory settings baseline; agree the data migration scope from [`DATA_MIGRATION.md`](./DATA_MIGRATION.md) §1; confirm the client dependency list (§4) |
| 2. Configuration | 3–6 | Configure departments, roles/RBAC, leave types and entitlement rules, claims categories, payroll groups, workflow alert rules, report templates; statutory configuration reviewed against CPF Board/IRAS/bank specs (see §6) |
| 3. Data migration (build) | 5–9 | Extract, map, transform and stage data per [`DATA_MIGRATION.md`](./DATA_MIGRATION.md) §2–4; overlaps with late Configuration since migrated data is needed to configure and test payroll groups realistically |
| 4. UAT (User Acceptance Testing) | 10–13 | SRCS HR, Payroll and a sample of line managers and employees test configured workflows against real (migrated) data in a staging environment; defects logged and triaged; UAT sign-off gate at end of week 13 |
| 5. Parallel payroll run | 14–17 | Two full monthly payroll cycles run in parallel with the legacy process, per [`DATA_MIGRATION.md`](./DATA_MIGRATION.md) §6; exit criteria in that document must be met before proceeding |
| 6. Go-live | 18 | Production cutover per [`DATA_MIGRATION.md`](./DATA_MIGRATION.md) §7; all users switch to the new system |
| 7. Hypercare | 19–22 | Elevated support presence (daily check-ins, faster informal response than standard SLA) as usage beds in; transitions to steady-state support per §7 below at the end of week 22 |

Weeks 5–9 and 3–6 deliberately overlap — data migration build work and late-stage
configuration inform each other and running them sequentially would add roughly 3–4 weeks
with no quality benefit.

## 2. Training plan

| Audience | Format | Duration | Timing |
|---|---|---|---|
| HR team (HR Executives, HR Managers) | Instructor-led, hands-on workshop in the configured system | 2 days | Weeks 10–11 (start of UAT, so trained users do the testing) |
| Payroll officers | Instructor-led, hands-on workshop covering payroll runs, statutory filings, and the parallel-run process specifically | 1.5 days, plus a dedicated 2-hour session before each parallel-run cycle | Weeks 10–11, then again at the start of week 14 (start of parallel run) |
| Line managers | Short instructor-led or recorded session covering approvals (leave, claims, requisitions), org chart, team performance and roster views | Half day (or a 90-minute recorded session with a live Q&A slot) | Week 16 (before go-live, after their team's data is stable) |
| All employees (Employee Self-Service) | Short recorded video walkthrough plus a one-page quick-start guide, covering login, payslips, leave requests, claims submission | 20–30 minutes self-paced | Week 17, with a repeat announcement in week 18 (go-live week) |
| System administrators (ADMIN role) | Technical handover session covering user/role management, audit log, statutory settings review process | 1 day | Week 17 |

All instructor-led sessions are delivered on-site in Singapore or via video conference, at
SRCS's preference. Recorded materials remain available to SRCS after go-live for onboarding
new staff, at no additional cost.

## 3. RACI — major workstreams

R = Responsible, A = Accountable, C = Consulted, I = Informed.

| Workstream | Us (Implementation Lead) | Us (Engineering) | SRCS HR Director | SRCS Payroll Lead | SRCS IT/Data Owner | SRCS Line Managers |
|---|---|---|---|---|---|---|
| Discovery and requirements confirmation | R | C | A | C | C | I |
| System configuration | R | R | A | C | I | I |
| Data extraction from legacy systems | C | I | I | C | A/R | I |
| Data mapping, cleansing, validation | R | C | I | C | A | I |
| UAT execution | C | I | R | R | C | C |
| UAT sign-off | I | I | A | A | I | I |
| Parallel payroll run | C | R | A | R | I | I |
| Parallel run exit sign-off | I | I | A | A | I | I |
| Training delivery | R | C | C | C | I | I |
| Go-live cutover | R | R | A | C | C | I |
| Hypercare | R | R | C | C | I | I |
| Post-go-live support | (per SUPPORT_MODEL_SLA.md) | (per SUPPORT_MODEL_SLA.md) | I | I | I | I |

## 4. Key milestones, dependencies and client obligations

| Milestone | Week | Depends on |
|---|---|---|
| Kick-off | 1 | Signed contract; SRCS project sponsor and data owner nominated |
| Discovery sign-off | 2 | SRCS provides current org chart, department list, and a sample legacy data export |
| Configuration complete | 6 | Discovery sign-off; SRCS confirms statutory settings baseline (CPF band, SDL, applicable IRAS forms) |
| Migration staging load validated | 9 | SRCS provides the full legacy data extract (§4 of DATA_MIGRATION.md, Gate 1) no later than week 5 |
| UAT sign-off | 13 | SRCS HR and Payroll complete testing and log/close all P1/P2 defects found |
| Parallel run exit | 17 | Two consecutive clean cycles per DATA_MIGRATION.md §6; Finance and HR Director sign-off |
| Go-live | 18 | All of the above; SRCS confirms cutover date and communicates it to staff |
| Hypercare complete / steady-state support begins | 22 | No open P1s; support handover confirmed |

**What SRCS must provide, and by when:**

- A nominated Project Sponsor and a nominated Data Owner, by kick-off (week 1).
- Current org chart, department list, and role assignments, by end of Discovery (week 2).
- A complete legacy HR/payroll data extract per [`DATA_MIGRATION.md`](./DATA_MIGRATION.md)
  §1, by week 5.
- Confirmation of current CPF/SDL/IRAS settings applicable to SRCS (e.g. any employees on
  non-standard CPF rates, SDL-exempt categories), by week 4.
- Availability of HR and Payroll staff for UAT (estimated 2–3 days each across weeks
  10–13) and for the two parallel-run cycles (estimated 1 day per cycle for
  reconciliation, weeks 14–17).
- Nominated UAT testers from at least 2 of the 8 departments, to represent the manager and
  employee perspective, by week 9.
- Sign-off authority confirmed (who signs UAT, who signs parallel-run exit, who signs
  go-live) — recommended to be the HR Director for HR/functional sign-off and Finance for
  payroll figures, by kick-off.

## 5. Assumptions and limitations

This section is deliberately explicit. We would rather SRCS know precisely what is being
delivered now than discover a gap after signature.

- **Statutory CPF/IRAS/GIRO values ship as structurally-correct demonstration
  configuration, not certified rates.** The system's statutory tables
  (`backend/app/services/statutory_config.py`) carry a hard-coded
  `REVIEW_BEFORE_PRODUCTION = True` flag, and this is surfaced both in the product's
  README and prominently on the in-app Statutory Settings page. These values **must be
  verified against CPF Board, IRAS and the receiving bank's current published rates and
  file specifications before any live (real-money) payroll run.** This verification is a
  named activity in Phase 2 (Configuration, weeks 3–6) and is re-confirmed before the
  parallel run begins (week 14).
- **The delivered system uses SQLite with `create_all` schema creation, not a migration
  tool, in its current build.** This is appropriate for the build, demonstration and UAT
  phases. For production, moving to PostgreSQL is a connection-string-level change (the
  application already uses SQLAlchemy as its data layer), and we would introduce Alembic
  for versioned, reversible schema migrations at that point. This is standard practice and
  is scoped as part of production hardening ahead of go-live, not a separate negotiation.
- **"Employee Self-Service (Web & Mobile)" is answered by a responsive web application,
  not a native iOS/Android app.** The self-service pages (`SelfService`, `MyPayslips`,
  `LeaveRequests`, `Claims`, etc.) are verified to work correctly down to a 375px-wide
  viewport (a standard mobile screen width), so staff can use them comfortably from a
  phone browser. A native app installed from the App Store/Play Store is a separate
  workstream, out of scope for this build, and would be scoped and quoted independently if
  SRCS requires it.
- **All demonstration data shown during Discovery, Configuration and early UAT is
  synthetic.** The seed dataset (`backend/app/seed.py`) generates invented names,
  deliberately non-real NRIC/FIN values (a fixed, obviously-fake checksum letter that no
  genuine Singapore identifier uses), and invented salaries and bank details. No real SRCS
  staff data appears until the migration described in
  [`DATA_MIGRATION.md`](./DATA_MIGRATION.md) is executed.
- **Workflow alerts run as an on-demand sweep, not a background scheduler, in the current
  build.** The alert-rule evaluation (`backend/app/services/alerts.py`,
  `evaluate_rules()`) is idempotent and is triggered either by a UI action on the
  `WorkflowAlerts` page or by calling its API endpoint directly — it does not yet run
  automatically on a timer. The hook point for a scheduled sweep (e.g. nightly) is
  identified in the code and is a small addition — wiring in a cron job or APScheduler job
  that calls the same `evaluate_rules()` function — which we include as part of production
  hardening ahead of go-live at no additional licence cost, scoped in Phase 2.

## 6. Post-go-live support transition

From the end of hypercare (week 22), support transitions fully to the model described in
[`SUPPORT_MODEL_SLA.md`](./SUPPORT_MODEL_SLA.md): the L1/L2/L3 tier structure, standard and
payroll-critical-window coverage hours, the severity and SLA tables, the escalation
ladder, and the monthly/quarterly account management cadence all take effect from that
date. During hypercare itself (weeks 19–22), support is more informal and higher-touch than
the standard SLA — the Implementation Lead and Engineering remain closely engaged with
daily check-ins — precisely so that the handover into the steady-state model is a
step-down in touch, not a step-up in risk.

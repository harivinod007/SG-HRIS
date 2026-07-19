# Support Model and Service Level Agreement

This document answers Section 8 of the Singapore Red Cross Society (SRCS) specification
(support and service levels), and the ongoing-support element of Section 1. It describes
the tiered support organisation, coverage hours, severity definitions, response and
resolution targets, the escalation ladder, account management arrangements, monthly
service reporting and the service credit regime that applies if we miss our own targets.
It should be read alongside [`IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md) (how
support is stood up at go-live) and [`LICENSING.md`](./LICENSING.md) (which support tier is
included in each subscription band). All times are Singapore Time (SGT, UTC+8) and all
figures are in Singapore Dollars (SGD) unless stated otherwise.

## 1. Support tier model

| Tier | Name | Staffed by | Owns | Escalates when |
|---|---|---|---|---|
| L1 | Service Desk | Trained service desk agents (native English, SGT hours) | First response, ticket triage and logging, password resets, access requests, "how do I" questions, known-issue workarounds from the runbook | Cannot resolve within 30 minutes of active work, or the issue matches an L2/L3 category (data discrepancy, calculation dispute, integration failure) |
| L2 | Application Support | Product specialists who know the SRCS configuration (statutory settings, workflow rules, org structure) | Configuration issues, report/workflow-rule troubleshooting, data correction requests, non-payroll functional bugs, user permission and RBAC issues | Requires a code change, database-level fix, or touches CPF/IRAS/GIRO calculation logic |
| L3 | Payroll Specialist + Engineering | A named payroll specialist (SGT-based) paired with the engineering team that built the statutory engine | CPF/IRAS/GIRO calculation defects, payroll-run failures, statutory file rejections by CPF Board/IRAS/the receiving bank, database-level data repair, security incidents, and any code-level defect | N/A — L3 is the top of the internal ladder; unresolved P1s escalate to the Account Director per §5 |

L1 and L2 are staffed from our Singapore support desk. L3 payroll specialist is a named
individual (see §5) backed by the engineering team that owns the payroll engine and
`statutory_config.py`. Every ticket is logged and tracked to closure regardless of which
tier resolves it; SRCS always sees a single ticket reference even when it moves between
tiers.

## 2. Coverage hours

| Period | Coverage |
|---|---|
| Standard support hours | Monday–Friday, 09:00–18:00 SGT (excludes Singapore public holidays) |
| Outside standard hours | P1 incidents only, via the 24-hour hotline (see §7); voicemail/portal tickets for P2–P4 are picked up at the next standard-hours start |
| **Payroll-critical window** | The 3 working days before each scheduled pay run through 1 working day after (typically the last 3 working days of the month through the 1st–2nd of the following month) — extended cover 08:00–20:00 SGT, and the L3 payroll specialist is on standby for P1/P2 payroll incidents throughout this window, including weekends if the pay date falls on or near one |

Outside standard hours and outside the payroll-critical window, P2–P4 tickets logged via
portal or email are acknowledged automatically and actioned from 09:00 SGT the next
business day. P1 always reaches a live responder through the 24-hour hotline, regardless
of window.

## 3. Severity definitions

| Severity | Definition | Example from this system |
|---|---|---|
| P1 — Critical | Payroll cannot complete on pay day; a live/production-wide outage; CPF, SDL or IRAS figures are wrong on a run that has already been calculated; a security breach or data exposure | The `PayrollRuns` calculation step fails or produces incorrect CPF employee/employer contributions on a run scheduled to pay same-day; the GIRO file cannot be generated or is rejected by the bank on pay day; no user in any role can log in |
| P2 — High | A core function is broken for a whole department or role, with no workaround, but payroll is not blocked | Leave approvals (`/leave/requests`) cannot be submitted or approved SRCS-wide; the Claims module returns errors for all users; the monthly IRAS IR8A batch export fails ahead of the filing deadline (but before the deadline is imminent) |
| P3 — Medium | A function is degraded, incorrect, or unavailable for a subset of users, with a workaround available | A single report in the Report Builder returns an incorrect column total; org chart fails to render for one department; a single employee's leave balance looks wrong pending investigation |
| P4 — Low | Cosmetic defect, minor UI issue, or a "how do I" / enhancement request | A label is misaligned on the `PerformanceHistory` page; a request to add an extra filter to the Attendance roster view |

## 4. Response and resolution SLA

Response time is measured from ticket creation (portal, email or hotline) to first
substantive human response. Resolution time is measured from ticket creation to a working
fix or accepted workaround in production.

| Severity | Response SLA | Resolution SLA | Coverage window this applies during |
|---|---|---|---|
| P1 — general | 30 minutes | 4 hours | 24/7 |
| **P1 — payroll-blocking** | **30 minutes** | **4 hours** | 24/7, including outside the payroll-critical window |
| P2 — general | 2 hours | 1 business day | Standard hours (extended during payroll-critical window) |
| P2 — payroll (non-blocking, e.g. a single employee's payslip) | 1 hour | 8 business hours | Standard hours, extended cover during payroll-critical window |
| P3 | 1 business day | 5 business days | Standard hours |
| P4 | 2 business days | Next scheduled release or 20 business days, whichever is sooner | Standard hours |

Payroll incidents are deliberately called out with their own row because a missed payroll
run has statutory and staff-welfare consequences that a generic P1 (e.g. a broken report)
does not — both carry the same numeric target, but the payroll row is never subject to any
grace period or discretionary extension.

## 5. Escalation ladder

| Step | Trigger | Contact | Typical timing |
|---|---|---|---|
| 1 | Ticket logged | L1 Service Desk Agent | Immediate — within response SLA |
| 2 | L1 cannot resolve, or ticket is P1/P2 on creation | L2 Application Support Lead | Within 15 minutes of L1 determining escalation is needed |
| 3 | L2 identifies a calculation, statutory or code-level cause | L3 Payroll Specialist (named individual, see §6) and/or Engineering Duty Lead | Within 30 minutes of L2 escalation for P1; within 2 hours for P2 |
| 4 | P1 unresolved 2 hours after logging, or any P1 during the payroll-critical window unresolved 1 hour after logging | Service Delivery Manager (named individual, see §6) | Immediate page, 24/7 |
| 5 | P1 unresolved 3 hours after logging, or SRCS requests executive escalation | Account Director (named individual, see §6) | Immediate page, 24/7; Account Director calls the SRCS HR Director directly |

Out-of-hours escalation for P1 uses the same ladder compressed into the timings above — the
24-hour hotline (§7) pages the on-call L2/L3 rotation directly; there is no "wait until
morning" step for P1 at any point in this ladder.

## 6. Dedicated account management

| Role | Responsibility | Cadence |
|---|---|---|
| Implementation Lead | Single point of contact during build and rollout; owns the plan in [`IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md) | Weekly status call during implementation (weeks 1 through go-live + hypercare) |
| Account Manager | Commercial relationship, licensing, renewals, named in the contract | Monthly check-in in steady state |
| Service Delivery Manager | Owns the support SLA, monthly service report, and is step 4 of the escalation ladder | Monthly service review meeting; on-call 24/7 for P1 escalation |
| L3 Payroll Specialist | Named payroll domain expert, first point of contact for anything statutory | Attends the payroll-critical-window standby each cycle; joins the quarterly service review |
| Account Director | Commercial and relationship owner, final internal escalation point | Quarterly service review; ad hoc for P1 executive escalation |

Cadence summary: **weekly** during implementation, **monthly** account/service check-ins in
steady state, **quarterly** formal service review (SLA performance, roadmap, satisfaction)
with the SRCS HR Director or their delegate.

## 7. Monthly service reporting

Every calendar month, the Service Delivery Manager issues a service report to the SRCS HR
Director covering:

- Ticket volume by severity and by module (payroll, leave, claims, etc.)
- Response and resolution SLA attainment by severity, against the targets in §4
- All P1/P2 incidents with root cause and corrective action
- Any service credits triggered, per the regime below
- Outstanding defects and their target fix release
- Uptime for the reporting month
- Upcoming statutory rate changes (CPF/IRAS/GIRO) being tracked for the following cycle

### Service credit regime

If a P1 or P2 resolution target is missed within a calendar month, a service credit is
applied against the following month's support fee (see [`LICENSING.md`](./LICENSING.md)
§5 for how support fees are structured):

| Missed target | Credit |
|---|---|
| P1 resolution SLA missed once in a calendar month | 5% of that month's support fee |
| P1 resolution SLA missed more than once in a calendar month | 10% of that month's support fee |
| P1 payroll-blocking SLA missed (any occurrence) | 15% of that month's support fee, applied automatically without SRCS needing to claim it |
| P2 resolution SLA missed 3 or more times in a calendar month | 5% of that month's support fee |

Service credits are capped at 30% of the month's support fee and are SRCS's exclusive
remedy for SLA misses covered by this regime; they do not affect the separate right to
terminate for repeated material breach set out in the master services agreement.

## 8. Support channels

| Channel | Accepts | Notes |
|---|---|---|
| Support portal (ticketing) | P2, P3, P4 (P1 also accepted but should be phoned in for the fastest response) | Primary channel for tracked, auditable tickets; attachments and screenshots supported |
| Email (support@ mailbox, monitored during standard hours, triaged into the portal) | P2, P3, P4 | Auto-acknowledged; converted to a portal ticket within 15 minutes during standard hours |
| 24-hour hotline | P1 only (P2 accepted outside standard hours if no portal access) | Answered by a live agent 24/7; this is the required channel for payroll-blocking incidents outside standard hours |

All channels feed the same ticket record — SRCS never has to re-explain an issue when it
is escalated between tiers or channels.

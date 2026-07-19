import { useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { Tabs } from '@/components/Tabs'

const SUPPORT_MODEL_SLA = `# Support Model and Service Level Agreement

This document answers Section 8 of the Singapore Red Cross Society (SRCS) specification (support and service levels), and the ongoing-support element of Section 1. It describes the tiered support organisation, coverage hours, severity definitions, response and resolution targets, the escalation ladder, account management arrangements, monthly service reporting and the service credit regime that applies if we miss our own targets. All times are Singapore Time (SGT, UTC+8) and all figures are in Singapore Dollars (SGD) unless stated otherwise.

## 1. Support tier model

| Tier | Name | Staffed by | Owns | Escalates when |
|---|---|---|---|---|
| L1 | Service Desk | Trained service desk agents (native English, SGT hours) | First response, ticket triage and logging, password resets, access requests, "how do I" questions, known-issue workarounds from the runbook | Cannot resolve within 30 minutes of active work, or the issue matches an L2/L3 category (data discrepancy, calculation dispute, integration failure) |
| L2 | Application Support | Product specialists who know the SRCS configuration (statutory settings, workflow rules, org structure) | Configuration issues, report/workflow-rule troubleshooting, data correction requests, non-payroll functional bugs, user permission and RBAC issues | Requires a code change, database-level fix, or touches CPF/IRAS/GIRO calculation logic |
| L3 | Payroll Specialist + Engineering | A named payroll specialist (SGT-based) paired with the engineering team that built the statutory engine | CPF/IRAS/GIRO calculation defects, payroll-run failures, statutory file rejections by CPF Board/IRAS/the receiving bank, database-level data repair, security incidents, and any code-level defect | N/A — L3 is the top of the internal ladder; unresolved P1s escalate to the Account Director per §5 |

L1 and L2 are staffed from our Singapore support desk. L3 payroll specialist is a named individual backed by the engineering team that owns the payroll engine and statutory_config.py. Every ticket is logged and tracked to closure regardless of which tier resolves it.

## 2. Coverage hours

| Period | Coverage |
|---|---|
| Standard support hours | Monday–Friday, 09:00–18:00 SGT (excludes Singapore public holidays) |
| Outside standard hours | P1 incidents only, via the 24-hour hotline |
| Payroll-critical window | The 3 working days before each scheduled pay run through 1 working day after — extended cover 08:00–20:00 SGT, and the L3 payroll specialist is on standby for P1/P2 payroll incidents throughout this window, including weekends if the pay date falls on or near one |

## 3. Severity definitions

| Severity | Definition | Example |
|---|---|---|
| P1 — Critical | Payroll cannot complete on pay day; a live/production-wide outage; CPF, SDL or IRAS figures are wrong on a run that has already been calculated; a security breach or data exposure | Payroll calculation step fails or produces incorrect CPF contributions on a run scheduled to pay same-day |
| P2 — High | A core function is broken for a whole department or role, with no workaround, but payroll is not blocked | Leave approvals cannot be submitted or approved SRCS-wide |
| P3 — Medium | A function is degraded, incorrect, or unavailable for a subset of users, with a workaround available | A single report in the Report Builder returns an incorrect column total |
| P4 — Low | Cosmetic defect, minor UI issue, or a "how do I" / enhancement request | A label is misaligned on a page |

## 4. Response and resolution SLA

| Severity | Response SLA | Resolution SLA | Coverage |
|---|---|---|---|
| P1 | 30 minutes | 4 hours | 24/7 |
| P2 — general | 2 hours | 1 business day | Standard hours |
| P2 — payroll (non-blocking) | 1 hour | 8 business hours | Standard hours, extended cover during payroll-critical window |
| P3 | 1 business day | 5 business days | Standard hours |
| P4 | 2 business days | Next scheduled release or 20 business days, whichever is sooner | Standard hours |

## 5. Escalation ladder

| Step | Trigger | Contact | Typical timing |
|---|---|---|---|
| 1 | Ticket logged | L1 Service Desk Agent | Immediate |
| 2 | L1 cannot resolve, or ticket is P1/P2 on creation | L2 Application Support Lead | Within 15 minutes |
| 3 | L2 identifies a calculation, statutory or code-level cause | L3 Payroll Specialist and/or Engineering Duty Lead | Within 30 minutes for P1; within 2 hours for P2 |
| 4 | P1 unresolved 2 hours after logging, or any P1 during payroll-critical window unresolved 1 hour after logging | Service Delivery Manager | Immediate page, 24/7 |
| 5 | P1 unresolved 3 hours after logging, or SRCS requests executive escalation | Account Director | Immediate page, 24/7 |

## 6. Account management

| Role | Responsibility | Cadence |
|---|---|---|
| Implementation Lead | Single point of contact during build and rollout | Weekly during implementation |
| Account Manager | Commercial relationship, licensing, renewals | Monthly check-in |
| Service Delivery Manager | Owns the support SLA and monthly service report | Monthly service review |
| L3 Payroll Specialist | Named payroll domain expert | Quarterly service review |
| Account Director | Commercial and relationship owner | Quarterly service review |

## 7. Monthly service reporting

Every calendar month, the Service Delivery Manager issues a service report covering ticket volume by severity and module, SLA attainment, P1/P2 root causes, service credits, outstanding defects, uptime and upcoming statutory rate changes.

### Service credit regime

| Missed target | Credit |
|---|---|
| P1 resolution SLA missed once in a month | 5% of that month's support fee |
| P1 resolution SLA missed more than once in a month | 10% |
| P1 payroll-blocking SLA missed | 15% |
| P2 resolution SLA missed 3 or more times in a month | 5% |

Credits are capped at 30% of the month's support fee.

## 8. Support channels

| Channel | Accepts | Notes |
|---|---|---|
| Support portal | P2–P4 (P1 accepted but should be phoned) | Primary channel for tracked, auditable tickets |
| Email | P2–P4 | Auto-acknowledged; converted to portal ticket within 15 minutes during standard hours |
| 24-hour hotline | P1 only | Answered by a live agent 24/7; required for payroll-blocking incidents outside standard hours |

All channels feed the same ticket record.`

const DATA_MIGRATION = `# Data Migration Approach

This document answers Section 7 of the SRCS specification — migration scope, field mapping approach, and explicit limitations on historical data. It covers what is migrated, what is not, how data is cleansed and reconciled, and the parallel payroll run that gives SRCS confidence before cutover.

## 1. Migration scope by entity

| Entity | Source | Target module | In scope |
|---|---|---|---|
| Employee master | Existing HR system / spreadsheet export | Employees | Yes |
| Organisation structure | Existing HR system / org chart | Departments, OrgChart | Yes |
| Payroll groups and pay elements | Existing payroll system | PayrollGroups | Yes (structure) |
| Payroll history | Existing payroll system | Opening YTD balances only | Limited |
| Leave balances | Existing leave system / spreadsheet | LeaveBalances | Yes — opening balances only |
| Leave transaction history | Existing leave system | Not migrated | No |
| Claims history | Existing claims process | Not migrated | No |
| Employee documents | Shared drive / physical files | Document storage | Yes — bulk load |
| Benefits enrolment | Existing HR system / insurer records | Benefits | Yes |
| Performance history | Existing appraisal records | PerformanceHistory | Partial |
| Training and certification records | Training records / spreadsheet | Certifications, TrainingCourses | Yes |
| Assets register | Asset/IT register, if one exists | Assets | Yes |
| Attendance/time records | Time clock or manual register | Attendance | Limited to 12 months |
| User accounts / login credentials | N/A | Not migrated | No |

## 2. Field mapping approach

Migration uses a staged transform-and-load approach:

1. **Extract** — source data is exported to CSV/XLSX.
2. **Map** — each source field is mapped to a target field in a jointly-owned mapping workbook.
3. **Transform** — values are normalised: money becomes integer cents, dates become ISO 8601.
4. **Load** — data is loaded into a staging environment first, never directly into production.
5. **Validate** — row counts, referential integrity and statutory field formats are checked.

## 3. Explicit limitations on historical data

- Payroll history is migrated as opening YTD balances plus a summary, not as recalculable payslips.
- Leave balances are migrated as opening balances only.
- Documents are migrated by bulk load, subject to PDF/JPEG/PNG/DOCX up to 10 MB per file.
- Attendance history is typically not migrated beyond the most recent 12 months.
- Anything the source system does not actually hold cannot be reconstructed.
- User accounts and passwords are never migrated.

## 4. Validation gates

| Gate | Activity | Sign-off owner |
|---|---|---|
| Gate 1 | SRCS confirms extract is complete and current | SRCS HR Director |
| Gate 2 | Mapping workbook reviewed and ambiguous fields resolved | SRCS data owner + Migration Lead |
| Gate 3 | Cleansing complete | SRCS data owner |
| Gate 4 | Staging load validated | Migration Lead |
| Gate 5 | Business validation spot-check | SRCS HR Director and Payroll Lead |
| Gate 6 | Production load approved | SRCS HR Director |

## 5. Reconciliation approach

For every entity, reconciliation compares source record count, staged record count and loaded record count, with any variance explained before sign-off. For payroll, it additionally compares per employee YTD gross pay, YTD employee CPF, YTD employer CPF and YTD SDL between the legacy report and the loaded opening balance.

## 6. Parallel payroll run

Two full monthly payroll cycles are run in parallel — the new system calculating alongside the legacy system — before the new system becomes the sole system of record. Exit criteria include:

- Two consecutive monthly cycles with zero variance in net pay per employee.
- Two consecutive monthly cycles with zero variance in employee and employer CPF contributions per employee.
- Any variance investigated, explained in writing and accepted.
- GIRO output file validated against the bank's file specification.
- Sign-off from both SRCS HR Director and Finance.

## 7. Cutover plan and rollback position

1. Freeze changes in the legacy system from the agreed cutover date.
2. Take a final delta extract.
3. Load the delta and re-run validation on the delta only.
4. Switch live HR transactions to the new system.
5. Legacy system is retained read-only for a minimum of 6 months post-cutover.

Rollback within the first payroll cycle after go-live is operationally possible because the legacy system is frozen rather than decommissioned.`

const IMPLEMENTATION_PLAN = `# Implementation Plan

This document answers Section 7 of the SRCS specification — implementation approach, timeline, training and roll-out. It covers the phased timeline, training plan, responsibilities (RACI), key milestones and client dependencies.

## 1. Phased timeline

Total duration: **22 weeks** from kick-off to end of hypercare, for an organisation of 45–200 staff across 8 departments. Week counts are confirmed at the end of Discovery.

| Phase | Weeks | Description |
|---|---|---|
| 1. Discovery | 1–2 | Confirm org structure, departments, roles, payroll groups, leave types, statutory settings baseline; agree migration scope |
| 2. Configuration | 3–6 | Configure departments, roles/RBAC, leave types and entitlement rules, claims categories, payroll groups, workflow alert rules, report templates |
| 3. Data migration (build) | 5–9 | Extract, map, transform and stage data; overlaps with late Configuration |
| 4. UAT | 10–13 | SRCS HR, Payroll and a sample of line managers and employees test configured workflows against real migrated data |
| 5. Parallel payroll run | 14–17 | Two full monthly payroll cycles run in parallel with the legacy process |
| 6. Go-live | 18 | Production cutover |
| 7. Hypercare | 19–22 | Elevated support presence as usage beds in |

## 2. Training plan

| Audience | Format | Duration | Timing |
|---|---|---|---|
| HR team | Instructor-led, hands-on workshop | 2 days | Weeks 10–11 |
| Payroll officers | Instructor-led workshop + parallel-run sessions | 1.5 days + 2h per cycle | Weeks 10–11 and 14 |
| Line managers | Instructor-led or recorded session | Half day | Week 16 |
| All employees | Recorded video + quick-start guide | 20–30 minutes | Week 17 |
| System administrators | Technical handover session | 1 day | Week 17 |

## 3. RACI summary

- Discovery and requirements: Implementation Lead (R), Engineering (C), SRCS HR Director (A).
- System configuration: Implementation Lead (R), Engineering (R), SRCS HR Director (A).
- Data extraction: SRCS IT/Data Owner (A/R).
- Data mapping and validation: Implementation Lead (R), SRCS Data Owner (A).
- UAT execution: SRCS HR and Payroll (R).
- Parallel payroll run: Engineering (R), SRCS HR Director and Payroll Lead (A).
- Training delivery: Implementation Lead (R).
- Go-live and hypercare: Implementation Lead and Engineering (R), SRCS HR Director (A).

## 4. Key milestones and dependencies

| Milestone | Week | Depends on |
|---|---|---|
| Kick-off | 1 | Signed contract; SRCS project sponsor and data owner nominated |
| Discovery sign-off | 2 | SRCS provides current org chart, department list and sample legacy data export |
| Configuration complete | 6 | Discovery sign-off; SRCS confirms statutory settings baseline |
| Migration staging load validated | 9 | Full legacy data extract provided no later than week 5 |
| UAT sign-off | 13 | SRCS HR and Payroll complete testing and close all P1/P2 defects |
| Parallel run exit | 17 | Two consecutive clean cycles; Finance and HR Director sign-off |
| Go-live | 18 | All of the above; SRCS confirms cutover date |
| Hypercare complete | 22 | No open P1s; support handover confirmed |

## 5. Assumptions and limitations

- Statutory CPF/IRAS/GIRO values ship as structurally-correct demonstration configuration, not certified rates. They must be verified against current published rates before any live payroll run.
- The delivered system uses SQLite with create_all schema creation, appropriate for build, demonstration and UAT. Production moves to PostgreSQL with Alembic migrations.
- Employee Self-Service is a responsive web application, not a native mobile app. It is verified down to a 375px viewport.
- All demonstration data is synthetic.
- Workflow alerts run on-demand, not on a background scheduler. A scheduled sweep is a small production-hardening addition.`

const LICENSING = `# Licensing and Commercial Model

This document answers Section 9 of the SRCS specification — subscription model, module bundling, what is included versus chargeable, implementation fees, support pricing, renewal terms and a worked total-cost-of-ownership example. All figures are in SGD and are indicative, pending final scoping after Discovery.

## 1. Subscription model

Pricing is per-employee-per-month (PEPM), banded by headcount.

| Headcount band | Core tier (PEPM) | Annual commitment (PEPM) | Annual discount |
|---|---|---|---|
| 1–50 employees | 14.00 | 11.90 | 15% |
| 51–100 employees | 12.50 | 10.60 | 15% |
| 101–150 employees | 11.00 | 9.35 | 15% |
| 151–200 employees | 9.80 | 8.35 | 15% |

## 2. Module bundling

| Bundle | Modules | Included in |
|---|---|---|
| Core | Core HR, Payroll, Leave, Claims | Core tier PEPM rate |
| Add-on: Performance | Performance cycles, goals, reviews, ranking, history | +SGD 1.50 PEPM |
| Add-on: Recruitment | Requisitions, vacancies, candidates, applications, interviews, offers | +SGD 1.80 PEPM |
| Add-on: Learning | Training courses, enrolments, certifications, history | +SGD 1.20 PEPM |
| Add-on: Time & Attendance | Clock-in/out, roster, overtime | +SGD 1.60 PEPM |

Benefits administration, workflow alerts, reporting and administration are included in Core at no extra charge.

## 3. Included vs chargeable

Included: hosting, software updates, statutory rate updates once verified, standard support, two refresher training sessions per year, annual statutory configuration re-verification.

Chargeable: initial implementation, data migration, custom reports beyond the Report Builder, third-party integrations, additional training days, bespoke workflow rules, on-site training travel.

## 4. One-time implementation fees

Indicative for a 45–200 employee organisation with a single legal entity and standard Singapore statutory requirements.

| Item | Indicative fee (SGD) |
|---|---|
| Discovery and configuration | 18,000 |
| Data migration — Core entities | 12,000 |
| Data migration — Payroll history | 6,000 |
| Data migration — Document bulk load | 4,000 |
| UAT facilitation and defect triage | 8,000 |
| Parallel payroll run support | 7,000 |
| Training delivery | 9,000 |
| Go-live cutover and hypercare | 10,000 |
| **Indicative total** | **74,000** |

## 5. Support tiers

| Tier | What it adds | Price |
|---|---|---|
| Standard | Included in Core — L1/L2/L3, standard hours, P1–P4 SLAs, payroll-critical-window cover, monthly reporting | Included |
| Enhanced | Named Service Delivery Manager with monthly reviews; response SLA reduced by 25% | +12% of subscription fee |
| Premium | Enhanced plus a dedicated named L3 payroll specialist and quarterly on-site review | +25% of subscription fee |

## 6. Renewal, uplift, termination and extraction

- Subscription auto-renews for 12-month terms unless 90 days' notice is given.
- Annual uplift is capped at the lower of Singapore CPI increase or 5%.
- Termination for material uncured breach requires 30 days to cure; termination for convenience requires 90 days.
- On termination, SRCS receives a full data export within 30 days and read-only access for 60 days.

## 7. Non-profit discount

SRCS qualifies for a 10% non-profit discount against subscription and implementation fees, subject to maintaining its registered charity status.

## 8. Worked TCO example — 150 employees, 3 years

Assumptions: 150 employees, Core + Performance + Time & Attendance, annual commitment, Standard support, non-profit discount, no CPI uplift in Year 1.

| Item | Year 1 | Year 2 | Year 3 |
|---|---|---|---|
| Subscription after discount | 20,169 | 21,178 | 22,237 |
| Implementation (discounted) | 66,600 | — | — |
| **Total for year** | **86,769** | **21,178** | **22,237** |
| **Cumulative 3-year total** | — | — | **130,184** |

Indicative 3-year total cost of ownership: approximately SGD 130,000.`

const DOCS: { key: string; label: string; content: string }[] = [
  { key: 'support', label: 'Support SLA', content: SUPPORT_MODEL_SLA },
  { key: 'migration', label: 'Data migration', content: DATA_MIGRATION },
  { key: 'implementation', label: 'Implementation plan', content: IMPLEMENTATION_PLAN },
  { key: 'licensing', label: 'Licensing', content: LICENSING },
]

function renderMarkdown(source: string): JSX.Element {
  const lines = source.split('\n')
  const elements: JSX.Element[] = []
  let buffer: string[] = []
  let listItems: string[] = []
  let inTable = false
  let tableRows: string[] = []

  function flushParagraph() {
    if (buffer.length > 0) {
      elements.push(
        <p key={elements.length} className="mb-4 text-body text-stone-700">
          {buffer.join(' ')}
        </p>,
      )
      buffer = []
    }
  }

  function flushList() {
    if (listItems.length > 0) {
      elements.push(
        <ul key={elements.length} className="mb-4 list-disc space-y-1 pl-6 text-body text-stone-700">
          {listItems.map((item, index) => (
            <li key={index}>{item}</li>
          ))}
        </ul>,
      )
      listItems = []
    }
  }

  function flushTable() {
    if (tableRows.length > 0) {
      const [header, _separator, ...body] = tableRows
      const headers = header.split('|').map((cell) => cell.trim()).filter(Boolean)
      elements.push(
        <div key={elements.length} className="mb-4 overflow-x-auto">
          <table className="w-full border-collapse text-meta">
            <thead className="border-b border-stone-200 bg-stone-50/60">
              <tr>
                {headers.map((cell, index) => (
                  <th key={index} className="th text-left">{cell}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100">
              {body.map((row, rowIndex) => {
                const cells = row.split('|').map((cell) => cell.trim()).filter(Boolean)
                return (
                  <tr key={rowIndex}>
                    {cells.map((cell, cellIndex) => (
                      <td key={cellIndex} className="td">{cell}</td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>,
      )
      tableRows = []
    }
  }

  for (const line of lines) {
    const trimmed = line.trim()

    if (trimmed.startsWith('|')) {
      flushParagraph()
      flushList()
      inTable = true
      tableRows.push(trimmed)
      continue
    }

    if (inTable) {
      flushTable()
      inTable = false
    }

    if (trimmed.startsWith('# ')) {
      flushParagraph()
      flushList()
      elements.push(
        <h1 key={elements.length} className="mb-4 text-display text-stone-900">
          {trimmed.slice(2)}
        </h1>,
      )
    } else if (trimmed.startsWith('## ')) {
      flushParagraph()
      flushList()
      elements.push(
        <h2 key={elements.length} className="mb-3 mt-6 text-heading text-stone-900">
          {trimmed.slice(3)}
        </h2>,
      )
    } else if (trimmed.startsWith('### ')) {
      flushParagraph()
      flushList()
      elements.push(
        <h3 key={elements.length} className="mb-2 mt-4 text-title text-stone-800">
          {trimmed.slice(4)}
        </h3>,
      )
    } else if (/^[-*]\s/.test(trimmed)) {
      flushParagraph()
      listItems.push(trimmed.replace(/^[-*]\s/, ''))
    } else if (trimmed === '') {
      flushParagraph()
      flushList()
    } else {
      flushList()
      buffer.push(trimmed)
    }
  }

  flushParagraph()
  flushList()
  flushTable()

  return <>{elements}</>
}

export default function ServiceCentre() {
  const [active, setActive] = useState('support')

  return (
    <>
      <PageHeader
        title="Service centre"
        description="Support model, data migration, implementation plan and licensing reference."
      />

      <div className="card overflow-hidden">
        <Tabs tabs={DOCS.map((doc) => ({ key: doc.key, label: doc.label }))} active={active} onChange={setActive} />
        <div className="p-5 sm:p-6">
          {
            DOCS.find((doc) => doc.key === active)?.content
              ? renderMarkdown(DOCS.find((doc) => doc.key === active)!.content)
              : null
          }
        </div>
      </div>
    </>
  )
}

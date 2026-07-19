# Licensing and Commercial Model

This document answers Section 9 of the Singapore Red Cross Society (SRCS) specification —
the subscription model, module bundling, what is included versus chargeable, implementation
fees, support pricing, renewal terms, and a worked total-cost-of-ownership example. All
figures are in Singapore Dollars (SGD) and are **indicative, pending final scoping** against
SRCS's confirmed headcount, module selection and data condition following Discovery (see
[`IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md) §1). It should be read alongside
[`SUPPORT_MODEL_SLA.md`](./SUPPORT_MODEL_SLA.md) (what each support tier covers) and
[`DATA_MIGRATION.md`](./DATA_MIGRATION.md) (migration, which is a chargeable one-time item
below).

## 1. Subscription model

Pricing is per-employee-per-month (PEPM), banded by headcount, reflecting fixed platform
overheads amortising better at larger headcounts. Figures below are indicative.

| Headcount band | Core tier (PEPM, SGD) | Core tier — annual commitment (PEPM equivalent, SGD) | Annual discount |
|---|---|---|---|
| 1–50 employees | 14.00 | 11.90 | 15% |
| 51–100 employees | 12.50 | 10.60 | 15% |
| 101–150 employees | 11.00 | 9.35 | 15% |
| 151–200 employees | 9.80 | 8.35 | 15% |

"Annual commitment" means SRCS commits to a 12-month term paid annually or quarterly in
advance, rather than month-to-month; the discounted PEPM rate applies for that term. These
rates are indicative pending final scoping of SRCS's confirmed headcount and selected
modules following Discovery.

## 2. Module bundling

| Bundle | Modules | Included in |
|---|---|---|
| **Core** | Core HR (employee master, org chart, self-service), Payroll (runs, statutory filings, payslips), Leave (requests, balances, calendar), Claims | Core tier PEPM rate above |
| **Add-on: Performance** | Performance cycles, goals, reviews, department ranking, history | +SGD 1.50 PEPM |
| **Add-on: Recruitment** | Requisitions, vacancies, candidates, applications, interviews, offers | +SGD 1.80 PEPM |
| **Add-on: Learning** | Training courses, enrolments, certifications, history | +SGD 1.20 PEPM |
| **Add-on: Time & Attendance** | Clock-in/out, roster, overtime | +SGD 1.60 PEPM |

Benefits administration, workflow alerts, reporting (standard and ad-hoc report builder),
and administration (users/roles, audit log) are included in the Core bundle at no extra
charge, as they support Core HR and Payroll directly.

A "Full Suite" package bundling all four add-ons alongside Core is offered at a 20% discount
against summing the items individually — indicative full-suite uplift of SGD 4.90 PEPM
rather than SGD 6.10 PEPM if purchased separately.

## 3. Included vs chargeable

| Included in subscription | Chargeable (one-time or as-used) |
|---|---|
| Hosting (application, database, backups) | Initial implementation (see §4) |
| Software updates and new feature releases | Data migration from legacy systems (see [`DATA_MIGRATION.md`](./DATA_MIGRATION.md)) |
| Statutory rate updates (CPF, IRAS, SDL, GIRO format changes) once verified and released | Custom reports beyond what the in-app Report Builder can produce |
| Standard support (per [`SUPPORT_MODEL_SLA.md`](./SUPPORT_MODEL_SLA.md), tier per §5 below) | Integrations with third-party systems (e.g. accounting software, e-payment gateways) not already part of the core build |
| 2 refresher/new-feature training sessions per year (up to half a day each) | Additional training days beyond the 2 included per year, or bespoke training materials |
| Standard uptime monitoring and security patching | Bespoke workflow rules or approval chains beyond the configurable rule engine already in the product |
| Annual statutory configuration re-verification (see [`IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md) §5) | On-site training delivery travel costs, if applicable |

## 4. One-time implementation fees

Indicative for a 45–200 employee organisation with a single legal entity and standard
Singapore statutory requirements; final figure confirmed after Discovery.

| Item | Indicative fee (SGD) |
|---|---|
| Discovery and configuration (Implementation Plan phases 1–2) | 18,000 |
| Data migration — Core entities (employee master, org structure, leave/benefits opening balances) | 12,000 |
| Data migration — Payroll history (opening YTD balances, per DATA_MIGRATION.md §3) | 6,000 |
| Data migration — Document bulk load (per DATA_MIGRATION.md §3 size/format limits) | 4,000 |
| UAT facilitation and defect triage | 8,000 |
| Parallel payroll run support (2 cycles, per DATA_MIGRATION.md §6) | 7,000 |
| Training delivery (per IMPLEMENTATION_PLAN.md §2, all audiences) | 9,000 |
| Go-live cutover and hypercare (4 weeks) | 10,000 |
| **Indicative total implementation** | **74,000** |

These figures assume standard scope as described in [`IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md);
non-standard legacy systems, multiple legal entities, or unusually poor source data quality
would be quoted separately after Discovery.

## 5. Support tiers mapped to price bands

Aligned to the tier model in [`SUPPORT_MODEL_SLA.md`](./SUPPORT_MODEL_SLA.md) §1.

| Support tier | What it adds over Core subscription | Price |
|---|---|---|
| Standard | Included in Core subscription PEPM rate — L1/L2/L3 access, standard coverage hours (Mon–Fri 09:00–18:00 SGT), P1–P4 SLAs, payroll-critical-window extended cover, monthly service reporting | Included |
| Enhanced | Named Service Delivery Manager with monthly (not just quarterly) review meetings; response SLA reduced by 25% across P1–P3 | +12% of subscription fee |
| Premium | All of Enhanced, plus a dedicated named L3 payroll specialist retained specifically for SRCS (rather than shared across the support desk's client base), and a quarterly on-site service review | +25% of subscription fee |

The service credit regime in [`SUPPORT_MODEL_SLA.md`](./SUPPORT_MODEL_SLA.md) §7 applies at
all three tiers, calculated against whichever support fee is in force.

## 6. Renewal, annual uplift, termination and data extraction

- **Renewal**: the subscription auto-renews for successive 12-month terms unless either
  party gives 90 days' written notice before the renewal date.
- **Annual uplift**: the PEPM rate may increase at each renewal, capped at the Singapore
  **CPI (all items) increase for the preceding 12 months, or 5%, whichever is lower**. This
  cap is stated in the master services agreement and is not a "up to" ceiling we reserve
  the right to exceed — it is a hard cap.
- **Termination**: either party may terminate for material uncured breach with 30 days'
  written notice to cure. SRCS may also terminate for convenience with 90 days' written
  notice; fees are payable pro-rata to the effective termination date, with no additional
  early-termination penalty after the first 12 months of the initial term.
- **Data extraction on termination**: SRCS is entitled to a full export of its data (all
  entities in [`DATA_MIGRATION.md`](./DATA_MIGRATION.md) §1, in the same neutral CSV/XLSX
  format used for migration in) at no charge, provided within 30 days of a termination
  request. Read-only access to the production system is maintained for 60 days after the
  termination effective date to allow SRCS to complete its own verification of the export,
  after which data is securely deleted per our data retention policy.

## 7. Non-profit discount

As a registered Singapore charity and Institution of a Public Character, SRCS qualifies for
a **10% non-profit discount** against both the subscription PEPM rate (§1) and the one-time
implementation fees (§4), reflected in the worked example below. This discount is subject
to SRCS maintaining its registered charity status and is confirmed annually at renewal.

## 8. Worked total cost of ownership — 150 employees, 3 years

Assumptions: 150 employees (mid-point of the 101–150 band), Core bundle plus the
Performance and Time & Attendance add-ons (a realistic combination for an organisation this
size), annual commitment, Standard support tier, non-profit discount applied, no CPI uplift
assumed in Year 1 (uplift shown from Year 2 onward at the 5% cap for illustration —
actual CPI-linked uplift would typically be lower).

| Item | Year 1 (SGD) | Year 2 (SGD) | Year 3 (SGD) |
|---|---|---|---|
| Subscription — Core (101–150 band, annual commitment PEPM 9.35 x 150 x 12) | 16,830 | 17,672 (+5% cap) | 18,555 |
| Subscription — Performance add-on (1.50 x 150 x 12) | 2,700 | 2,835 | 2,977 |
| Subscription — Time & Attendance add-on (1.60 x 150 x 12) | 2,880 | 3,024 | 3,176 |
| Subtotal subscription | 22,410 | 23,531 | 24,708 |
| Non-profit discount (10%) | (2,241) | (2,353) | (2,471) |
| Subscription after discount | 20,169 | 21,178 | 22,237 |
| One-time implementation (from §4, 10% non-profit discount applied: 74,000 x 0.9) | 66,600 | — | — |
| **Total for year** | **86,769** | **21,178** | **22,237** |
| **Cumulative 3-year total** | 86,769 | 107,947 | **130,184** |

**Indicative 3-year total cost of ownership: approximately SGD 130,000** for a 150-employee
deployment with the Core bundle plus Performance and Time & Attendance, Standard support,
and the non-profit discount applied. This excludes any additional training days,
integrations, or custom reporting SRCS may request beyond what is included (§3), and is
provided for budgeting purposes — final pricing is confirmed in a formal quotation
following Discovery.

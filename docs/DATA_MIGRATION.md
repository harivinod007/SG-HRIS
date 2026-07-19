# Data Migration Approach

This document answers Section 7 of the Singapore Red Cross Society (SRCS) specification —
migration scope, field mapping approach, and, explicitly, the limitations on historical
data that the specification asks us to state. It covers what is migrated, what is not,
how data is cleansed and reconciled, and the parallel payroll run that gives SRCS
confidence before cutover. It should be read alongside
[`IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md) (where migration sits in the overall
timeline) and [`SUPPORT_MODEL_SLA.md`](./SUPPORT_MODEL_SLA.md) (support during and after
cutover). All figures are in Singapore Dollars (SGD); all dates are Singapore Time (SGT).

## 1. Migration scope by entity

Volume estimates assume an organisation of 45–200 staff across 8 departments, consistent
with SRCS's stated headcount range.

| Entity | Source | Volume estimate | Target module | In scope |
|---|---|---|---|---|
| Employee master (personal, employment, bank, statutory IDs) | Existing HR system / spreadsheet export | 45–200 active records, plus ~50–150 inactive/historical | Employees (`/employees`) | Yes |
| Organisation structure (departments, reporting lines) | Existing HR system / org chart | 8 departments, up to ~200 reporting relationships | Departments, `OrgChart` | Yes |
| Payroll groups and pay elements | Existing payroll system | Typically 3–6 payroll groups | `PayrollGroups` | Yes (structure); see §3 for history |
| Payroll history (payslip detail) | Existing payroll system | 12–36 months of monthly payslips per active employee | Opening YTD balances only — see §3 | Limited — see §3 |
| Leave balances | Existing leave system / spreadsheet | 1 balance row per employee per leave type (typically 4–6 types) | `LeaveBalances` | Yes — opening balances only, not transaction history |
| Leave transaction history | Existing leave system | Multiple years of applications | Not migrated | No — see §3 |
| Claims history | Existing claims process (often manual/paper or spreadsheet) | Varies widely | Not migrated | No — claims restart clean at go-live |
| Employee documents (contracts, certificates, ID scans) | Shared drive / physical files | Estimated 5–15 documents per active employee | Document storage linked to `EmployeeDetail` | Yes — bulk load, subject to the limits in §3 |
| Benefits enrolment | Existing HR system / insurer records | 1–3 benefit elections per active employee | `Benefits` | Yes — current elections only |
| Performance history | Existing appraisal records (often paper-based) | 1 cycle per year per employee, where it exists | `PerformanceHistory` | Partial — most recent completed cycle only, if in a usable digital format |
| Training and certification records | Training records / spreadsheet | Varies | `Certifications`, `TrainingCourses` | Yes — current valid certifications only, not full course history |
| Assets register | Asset/IT register, if one exists | Varies | `Assets` | Yes, if a source register exists |
| Attendance/time records | Time clock or manual register | Daily records | `Attendance` | Limited to the most recent 12 months — see §3 |
| User accounts / login credentials | N/A | N/A | Not migrated | No — all users are issued fresh credentials at go-live for security |

## 2. Field mapping approach

Rather than enumerate every field in this document, migration uses a **staged
transform-and-load approach**:

1. **Extract** — source data is exported to a neutral format (CSV/XLSX) directly from the
   legacy system or from the spreadsheets/registers currently used, with SRCS confirming
   the extract is a full and current copy.
2. **Map** — each source field is mapped to a target field in the new schema using a
   mapping workbook maintained jointly by our migration lead and SRCS's nominated data
   owner (see §4). Fields with no direct equivalent are flagged for a manual decision
   (drop, derive, or manually populate).
3. **Transform** — values are normalised to the target's rules — most importantly the
   [money rule](./CONTRACT.md) (all monetary values become integer cents at the API
   boundary, `Numeric(12,2)` in the database — no floats), and dates to ISO 8601.
4. **Load** — data is loaded into a staging environment first, never directly into the
   production database.
5. **Validate** — see §4.

### Worked example: employee master

| Source field (typical legacy export) | Target field | Transform |
|---|---|---|
| `Emp No` / `Staff ID` | `Employee.employee_number` | Direct copy; SRCS confirms uniqueness before load |
| `Full Name` (single field) | `Employee.first_name`, `Employee.last_name` | Split on last space; manually reviewed for names that don't split cleanly (common with some naming conventions) |
| `NRIC/FIN` | `Employee.nric_fin` | Copied as-is into the encrypted-at-rest field; validated against the standard NRIC/FIN checksum format before load |
| `DOB` (various formats, e.g. `DD/MM/YY`) | `Employee.date_of_birth` | Parsed and normalised to ISO date; any ambiguous two-digit years resolved against a stated pivot year, confirmed with SRCS |
| `Dept Code` | `Employee.department_id` | Looked up against the already-migrated department table; unmatched codes are rejected and queued for SRCS to resolve, not silently dropped |
| `Basic Pay` | `PayrollGroup` / `Employee` compensation field, cents | Currency string cleaned of formatting (`$`, commas), converted to cents, e.g. `"$3,450.00"` -> `345000` |
| `Bank Acct No` | `Employee.bank_account_number` (encrypted) | Copied as-is; format-validated against the receiving bank's account number length rules |
| `Date Joined` | `Employee.date_of_joining` | Parsed and normalised to ISO date |

The same approach — extract, map with a jointly-owned workbook, transform, stage, validate
— is applied to every entity in §1; the employee master is the most complex and is shown
in full as the reference pattern.

## 3. Explicit limitations on historical data

We are deliberately explicit about what does **not** transfer, so SRCS can plan around it
rather than discover it after go-live:

- **Payroll history is migrated as opening year-to-date (YTD) balances plus a summary, not
  as recalculable payslips.** For each active employee, we load YTD gross pay, YTD
  employee/employer CPF, YTD SDL and YTD any other statutory contributions as of the
  cutover date, so that the first payslip generated in the new system produces a correct
  YTD figure. Individual historical payslips before the agreed cut-off (recommended: the
  start of the current calendar year, or the last IRAS filing year, whichever SRCS
  prefers) are **not** re-entered as line-by-line, recalculable records in the new system.
  If SRCS needs to produce a historical payslip from before the cut-off, this is done from
  the legacy system's own export/archive, which SRCS should retain — we do not delete or
  take over legacy system access as part of this project.
- **Leave balances are migrated as opening balances only**, not as a transaction history of
  every historical application, approval and adjustment. From go-live, all new leave
  activity is tracked in full within the new system; anything before cutover is a single
  net balance per employee per leave type.
- **Documents are migrated by bulk load, subject to a size and format limit.** We accept
  PDF, JPEG, PNG and DOCX up to 10 MB per file. Larger files (e.g. multi-page scanned
  contracts bundled as a single 40 MB PDF) must be split by SRCS before load, or will be
  attached manually as a chargeable service (see [`LICENSING.md`](./LICENSING.md) §3).
  Documents in unsupported or proprietary formats are not converted automatically.
- **Attendance history is typically not migrated beyond the most recent 12 months.**
  Attendance/time-clock data is high-volume and rapidly loses operational relevance —
  SRCS's own legacy attendance data is usually already partial (multiple systems or paper
  registers over the years) and reconciling more than a year of it rarely justifies the
  cost. Where SRCS specifically needs a longer window for a stated compliance or audit
  reason, this is scoped and quoted separately.
- **Anything the source system does not actually hold cannot be reconstructed.** In
  particular: if the legacy system does not retain a leave application's original approval
  chain, we cannot recreate a plausible-looking approval history in the new system —
  doing so would misrepresent who actually approved what. The same applies to any
  historical performance rating, disciplinary record or claim where the only surviving
  copy is a physical document that was not retained or scanned. We migrate what exists;
  we do not fabricate what doesn't.
- **User accounts and passwords are never migrated.** Every user is issued a fresh account
  at go-live (see [`IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md) §2), which is both a
  security best practice and a practical necessity — legacy credential hashes are rarely
  portable to a new system's hashing scheme.

## 4. Data cleansing and validation gates

| Gate | Activity | Sign-off owner |
|---|---|---|
| Gate 1 — Extract confirmed | SRCS confirms the extract is complete, current, and represents all active and relevant inactive records | SRCS HR Director (or nominated data owner) |
| Gate 2 — Mapping agreed | Mapping workbook reviewed field by field; unmapped/ambiguous fields resolved | SRCS nominated data owner + our Migration Lead |
| Gate 3 — Cleansing complete | Duplicate records, inconsistent department codes, malformed NRIC/FIN, and missing mandatory fields identified and corrected at source or flagged as accepted exceptions | SRCS nominated data owner |
| Gate 4 — Staging load validated | Data loaded to a non-production staging environment; automated checks confirm row counts, referential integrity (e.g. every employee has a valid department) and statutory field formats | Our Migration Lead |
| Gate 5 — Business validation | SRCS HR and Payroll teams spot-check a sample (minimum 20% of records or 30 records, whichever is greater, weighted toward edge cases — new joiners, resignees, employees on no-pay leave) against the source | SRCS HR Director and Payroll Lead |
| Gate 6 — Production load approved | Final go/no-go before the validated dataset is loaded to production | SRCS HR Director |

## 5. Reconciliation approach

For every entity in §1, reconciliation compares three counts: source record count, staged
record count, and loaded record count, with any variance explained (not just noted) before
sign-off. For payroll specifically, reconciliation additionally compares, per employee: YTD
gross pay, YTD employee CPF, YTD employer CPF, and YTD SDL between the legacy system's own
report and the loaded opening balance. **Sign-off criteria for accepting migrated data**:
zero unexplained variances in employee headcount and payroll YTD figures, and any accepted
exceptions (e.g. a deliberately excluded resigned employee) individually documented and
signed off by the SRCS HR Director — a variance is never simply "accepted" by omission.

## 6. Parallel payroll run

We recommend **two full monthly payroll cycles** run in parallel — the new system
calculating alongside the legacy system (or existing process) for two consecutive pay
runs — before the new system becomes the sole system of record for payroll.

**Why two cycles, not one:** a single parallel cycle only proves the system handles one
month's specific combination of new joiners, leavers, no-pay leave, bonuses and CPF
ceiling edge cases. A second, independent cycle — ideally one that includes at least one
mid-cycle change (a new joiner, a resignation, or a salary adjustment) — is needed to show
the result wasn't a coincidence of a quiet month. This is consistent with standard payroll
change-management practice and reflects the statutory review flag already present in the
codebase (`REVIEW_BEFORE_PRODUCTION` in `statutory_config.py` — see
[`IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md) §6), which requires CPF/IRAS/GIRO
values to be verified before any live run.

**Exit criteria for leaving parallel run** (all must be met):

- Two consecutive monthly cycles with **zero variance** in net pay per employee between
  the new system and the legacy/reference calculation.
- Two consecutive monthly cycles with **zero variance** in employee and employer CPF
  contributions per employee.
- Any variance that did occur during either cycle has been individually investigated,
  explained in writing, and the explanation accepted (not just the number corrected).
- The GIRO output file has been validated against the receiving bank's file specification
  (format, not necessarily a live test transaction) at least once during the parallel
  period.
- Sign-off recorded from **both** the SRCS HR Director and Finance (payroll has downstream
  accounting impact, so Finance sign-off is required alongside HR).

If either cycle shows an unexplained variance, parallel run extends by one further cycle
rather than proceeding to cutover on a partial pass.

## 7. Cutover plan and rollback position

**Cutover plan:**

1. Freeze changes in the legacy system from an agreed cutover date (recommended: the day
   after the final parallel-run payslip is issued and reconciled).
2. Take a final delta extract covering anything changed since the last staging load.
3. Load the delta, re-run the Gate 4/5 validation on the delta only.
4. Switch payroll processing, leave approval and all live HR transactions to the new
   system from the agreed go-live date.
5. Legacy system is retained in **read-only** form for a minimum of 6 months post-cutover
   for audit and historical lookup, per §3.

**Rollback position:** because the legacy system is frozen rather than decommissioned at
cutover, rollback within the first payroll cycle after go-live is operationally possible —
processing reverts to the legacy system for that cycle, and any transactions already
entered in the new system during the rollback window are exported and re-applied to
legacy. Rollback becomes progressively less practical after the second live cycle, since
by then leave, claims and attendance data exists only in the new system. We treat the
two-cycle parallel run in §6 as the primary risk control precisely so that rollback is a
contingency, not an expected step.

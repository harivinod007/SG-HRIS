import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { Avatar } from '@/components/DataTable'
import { Badge, StatusBadge } from '@/components/Badge'
import type { Tone } from '@/components/Badge'
import { ConfirmDialog, Drawer, Modal } from '@/components/Modal'
import { Checkbox, Select, TextInput } from '@/components/FormField'
import { SegmentedControl } from '@/components/Tabs'
import { DataState, StatSkeleton, TableSkeleton } from '@/components/States'
import { StatCard, Field } from '@/components/StatCard'
import { useToast } from '@/components/Toast'
import { api, withQuery } from '@/lib/api'
import type { Page } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { describeExpiry, expiryTone, formatDate, formatNumber } from '@/lib/format'

interface CertificationExpiringRead {
  employee_id: number
  employee_name: string
  training_course_id: number
  course_name: string
  certificate_no: string | null
  expires_on: string
  days_to_expiry: number
}

interface TrainingRecordRead {
  id: number
  employee_id: number
  training_course_id: number
  course_name: string | null
  completed_on: string
  score: number | null
  result: string
  certificate_no: string | null
  expires_on: string | null
  created_at: string
}

interface CertificationRead {
  id: number
  employee_id: number
  certification_name: string
  issuing_body: string | null
  certificate_no: string | null
  issued_on: string | null
  expires_on: string | null
  is_mandatory: boolean
  days_to_expiry: number | null
}

interface TrainingSummaryRead {
  total_courses: number
  mandatory_courses: number
  active_enrolments: number
  completions_last_30_days: number
  expiring_within_30_days: number
  mandatory_gaps: number
}

interface EmployeeRead {
  id: number
  staff_no: string
  full_name: string
  job_title: string | null
  department_name: string | null
  status: string
}

/** The lookahead windows offered by the tracker, in days. */
const WINDOW_OPTIONS = [
  { value: '30', label: '30d' },
  { value: '60', label: '60d' },
  { value: '90', label: '90d' },
  { value: '180', label: '180d' },
]

/**
 * Left-edge traffic-light band per row, keyed by the tone `expiryTone` already decided.
 * The thresholds live in format.ts — this map only paints them.
 */
const BAND_CLASSES: Record<Tone, string> = {
  danger: 'border-red-500 bg-red-50/50',
  warning: 'border-amber-500 bg-amber-50/50',
  success: 'border-emerald-500',
  neutral: 'border-stone-300',
  info: 'border-sky-500',
  brand: 'border-brand-500',
}

const EMPTY_CERTIFICATION = {
  employee_id: '',
  certification_name: '',
  issuing_body: '',
  certificate_no: '',
  issued_on: '',
  expires_on: '',
  is_mandatory: false,
}

/** Today as `YYYY-MM-DD`, the shape the enrolment endpoint expects for `enrolled_on`. */
function today(): string {
  return new Date().toISOString().slice(0, 10)
}

/**
 * Certification expiry tracker.
 *
 * Lists every certification falling due inside the chosen window, soonest (or most overdue)
 * first, banded red/amber/green from `expiryTone`. A row can be re-enrolled on its source
 * course — the closest thing the API offers to a renewal reminder — and clicking a row opens
 * that employee's full learning history and held certifications.
 */
export default function Certifications() {
  const toast = useToast()
  const { hasRole } = useAuth()
  const canManage = hasRole('ADMIN', 'HR_MANAGER', 'HR_EXEC', 'MANAGER')

  const [windowDays, setWindowDays] = useState('90')

  const trackerPath = withQuery('/api/training/certifications/expiring', {
    within_days: Number(windowDays),
  })
  const {
    data: expiring,
    loading,
    error,
    reload,
  } = useFetch<CertificationExpiringRead[]>(trackerPath, [trackerPath])

  const {
    data: summary,
    loading: summaryLoading,
    error: summaryError,
    reload: reloadSummary,
  } = useFetch<TrainingSummaryRead>('/api/training/summary')

  // Soonest first: negative day counts (already expired) sort to the very top.
  const rows = useMemo(
    () => [...(expiring ?? [])].sort((left, right) => left.days_to_expiry - right.days_to_expiry),
    [expiring],
  )

  // ---- Renewal (re-enrolment) ------------------------------------------------------
  const [renewing, setRenewing] = useState<CertificationExpiringRead | null>(null)
  const [renewRun, renewBusy] = useAction()

  async function confirmRenewal() {
    if (!renewing) return
    try {
      await renewRun(() =>
        api.post('/api/training/enrolments', {
          employee_id: renewing.employee_id,
          training_course_id: renewing.training_course_id,
          enrolled_on: today(),
        }),
      )
      toast.success(`Renewal scheduled for ${renewing.employee_name} on ${renewing.course_name}.`)
      setRenewing(null)
      reload()
      reloadSummary()
    } catch (caught) {
      // A duplicate active enrolment comes back as a 409 — show the server's own wording.
      toast.error(errorMessage(caught))
    }
  }

  // ---- Per-employee history drawer -------------------------------------------------
  const [selected, setSelected] = useState<CertificationExpiringRead | null>(null)
  const historyPath = selected ? `/api/training/history/${selected.employee_id}` : null
  const heldPath = selected ? `/api/employees/${selected.employee_id}/certifications` : null

  const {
    data: history,
    loading: historyLoading,
    error: historyError,
    reload: reloadHistory,
  } = useFetch<TrainingRecordRead[]>(historyPath, [historyPath])

  const {
    data: held,
    loading: heldLoading,
    error: heldError,
    reload: reloadHeld,
  } = useFetch<CertificationRead[]>(heldPath, [heldPath])

  // ---- Record a certification ------------------------------------------------------
  const [recordOpen, setRecordOpen] = useState(false)
  const [form, setForm] = useState(EMPTY_CERTIFICATION)
  const [formError, setFormError] = useState<string | null>(null)
  const [recordRun, recordBusy] = useAction()

  const { data: employeePage } = useFetch<Page<EmployeeRead>>(
    recordOpen ? withQuery('/api/employees', { page: 1, size: 200 }) : null,
    [recordOpen],
  )
  const employeeOptions = useMemo(
    () =>
      (employeePage?.items ?? []).map((employee) => ({
        value: employee.id,
        label: `${employee.full_name} · ${employee.staff_no}`,
      })),
    [employeePage],
  )

  function openRecord() {
    setForm(EMPTY_CERTIFICATION)
    setFormError(null)
    setRecordOpen(true)
  }

  async function submitCertification(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    if (!form.employee_id) {
      setFormError('Choose an employee.')
      return
    }
    try {
      await recordRun(() =>
        api.post(`/api/employees/${Number(form.employee_id)}/certifications`, {
          certification_name: form.certification_name,
          issuing_body: form.issuing_body || null,
          certificate_no: form.certificate_no || null,
          issued_on: form.issued_on || null,
          expires_on: form.expires_on || null,
          is_mandatory: form.is_mandatory,
        }),
      )
      toast.success('Certification recorded.')
      setRecordOpen(false)
      reload()
      reloadSummary()
    } catch (caught) {
      const message = errorMessage(caught)
      setFormError(message)
      toast.error(message)
    }
  }

  // ---- Columns ---------------------------------------------------------------------
  const columns: Column<CertificationExpiringRead>[] = [
    {
      key: 'employee',
      header: 'Employee',
      // The band is painted on the first cell so the traffic light reads down the left edge.
      render: (row) => (
        <div
          className={`-my-3 -ml-4 flex items-center gap-2.5 border-l-4 py-3 pl-3.5 ${BAND_CLASSES[expiryTone(row.days_to_expiry)]}`}
        >
          <Avatar name={row.employee_name} />
          <div className="min-w-0">
            <p className="truncate font-semibold text-stone-800">{row.employee_name}</p>
            <p className="text-micro text-stone-500 md:hidden">{row.course_name}</p>
          </div>
        </div>
      ),
      sortValue: (row) => row.employee_name,
    },
    {
      key: 'course',
      header: 'Certification',
      hideOnMobile: true,
      render: (row) => (
        <div className="min-w-0">
          <p className="truncate text-stone-800">{row.course_name}</p>
          <p className="text-micro text-stone-500">
            {row.certificate_no ? `Cert #${row.certificate_no}` : 'No certificate number'}
          </p>
        </div>
      ),
      sortValue: (row) => row.course_name,
    },
    {
      key: 'expires_on',
      header: 'Expires',
      hideOnMobile: true,
      render: (row) => <span className="tabular">{formatDate(row.expires_on)}</span>,
      sortValue: (row) => row.expires_on,
    },
    {
      key: 'countdown',
      header: 'Countdown',
      render: (row) => (
        <Badge tone={expiryTone(row.days_to_expiry)}>{describeExpiry(row.days_to_expiry)}</Badge>
      ),
      sortValue: (row) => row.days_to_expiry,
    },
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (row) => {
        if (!canManage) return null
        return (
          <button
            type="button"
            className="btn-secondary whitespace-nowrap px-2.5 py-1 text-micro"
            onClick={(event) => {
              event.stopPropagation()
              setRenewing(row)
            }}
          >
            Schedule renewal
          </button>
        )
      },
    },
  ]

  const historyColumns: Column<TrainingRecordRead>[] = [
    {
      key: 'course',
      header: 'Course',
      render: (row) => (
        <div className="min-w-0">
          <p className="truncate text-stone-800">{row.course_name ?? `Course #${row.training_course_id}`}</p>
          <p className="text-micro text-stone-500">
            Completed {formatDate(row.completed_on)}
            {row.certificate_no ? ` · #${row.certificate_no}` : ''}
          </p>
        </div>
      ),
    },
    {
      key: 'result',
      header: 'Result',
      render: (row) => (
        <div className="flex flex-col items-start gap-1">
          <StatusBadge status={row.result} />
          <span className="tabular text-micro text-stone-500">
            {row.score === null ? 'No score' : `Score ${row.score}`}
          </span>
        </div>
      ),
    },
    {
      key: 'expires_on',
      header: 'Expiry',
      align: 'right',
      render: (row) =>
        row.expires_on === null ? (
          <span className="text-stone-400">No expiry</span>
        ) : (
          <div className="flex flex-col items-end gap-1">
            <span className="tabular text-micro text-stone-500">{formatDate(row.expires_on)}</span>
            <Badge tone={expiryTone(daysUntil(row.expires_on))}>
              {describeExpiry(daysUntil(row.expires_on))}
            </Badge>
          </div>
        ),
    },
  ]

  return (
    <>
      <PageHeader
        title="Certifications"
        description="Statutory and professional certifications falling due, banded red / amber / green so the next renewal is never a surprise."
        actions={
          canManage && (
            <button type="button" className="btn-primary" onClick={openRecord}>
              Record certification
            </button>
          )
        }
      />

      <Section>
        <DataState
          loading={summaryLoading}
          error={summaryError}
          onRetry={reloadSummary}
          skeleton={<StatSkeleton count={4} />}
        >
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatCard
              label="Expiring in 30 days"
              value={formatNumber(summary?.expiring_within_30_days ?? 0)}
              tone={(summary?.expiring_within_30_days ?? 0) > 0 ? 'danger' : 'success'}
              hint="Certificates in the red band"
            />
            <StatCard
              label="Mandatory gaps"
              value={formatNumber(summary?.mandatory_gaps ?? 0)}
              tone={(summary?.mandatory_gaps ?? 0) > 0 ? 'warning' : 'success'}
              hint="Employees missing a required course"
            />
            <StatCard
              label="Mandatory courses"
              value={formatNumber(summary?.mandatory_courses ?? 0)}
              hint={`of ${formatNumber(summary?.total_courses ?? 0)} courses in the catalogue`}
            />
            <StatCard
              label="Active enrolments"
              value={formatNumber(summary?.active_enrolments ?? 0)}
              tone="info"
              hint={`${formatNumber(summary?.completions_last_30_days ?? 0)} completed in 30 days`}
            />
          </div>
        </DataState>
      </Section>

      <Section
        title="Expiry tracker"
        description="Soonest first. Rows already past their expiry date sit at the top."
        actions={
          <div className="flex items-center gap-2" role="group" aria-label="Expiry lookahead window">
            <span className="text-meta text-stone-500">Window</span>
            <SegmentedControl
              options={WINDOW_OPTIONS}
              value={windowDays}
              onChange={setWindowDays}
            />
          </div>
        }
      >
        <DataTable
          rows={rows}
          columns={columns}
          rowKey={(row) => `${row.employee_id}-${row.training_course_id}-${row.expires_on}`}
          loading={loading}
          error={error}
          onRetry={reload}
          onRowClick={setSelected}
          searchable
          searchPlaceholder="Search employee or certification…"
          searchFields={(row) => `${row.employee_name} ${row.course_name} ${row.certificate_no ?? ''}`}
          emptyTitle="Nothing expiring in this window"
          emptyDescription={`No certification falls due within ${windowDays} days. Widen the window to look further ahead.`}
        />
        <p className="mt-2 text-micro text-stone-400">
          Click a row for that employee's full learning history. “Schedule renewal” re-enrols them
          on the same course, dated today.
        </p>
      </Section>

      <ConfirmDialog
        open={renewing !== null}
        onClose={() => setRenewing(null)}
        onConfirm={confirmRenewal}
        title="Schedule renewal"
        message={
          renewing
            ? `Enrol ${renewing.employee_name} on ${renewing.course_name} again, effective ${formatDate(today())}? Their current certificate ${describeExpiry(renewing.days_to_expiry).toLowerCase()}.`
            : ''
        }
        confirmLabel="Schedule renewal"
        busy={renewBusy}
      />

      <Drawer
        open={selected !== null}
        onClose={() => setSelected(null)}
        title={selected ? selected.employee_name : 'Learning history'}
      >
        {selected && (
          <div className="space-y-6">
            <dl className="grid grid-cols-2 gap-4">
              <Field label="Certification">{selected.course_name}</Field>
              <Field label="Expires">{formatDate(selected.expires_on)}</Field>
            </dl>

            <div>
              <h3 className="mb-2 text-heading text-stone-900">Completed training</h3>
              <DataTable
                rows={history ?? []}
                columns={historyColumns}
                rowKey={(row) => row.id}
                loading={historyLoading}
                error={historyError}
                onRetry={reloadHistory}
                emptyTitle="No completed training"
                emptyDescription="This employee has no training records on file yet."
              />
            </div>

            <div>
              <h3 className="mb-2 text-heading text-stone-900">Certifications held</h3>
              <DataState
                loading={heldLoading}
                error={heldError}
                isEmpty={(held ?? []).length === 0}
                onRetry={reloadHeld}
                emptyTitle="No certifications recorded"
                emptyDescription="Nothing has been filed against this employee's profile."
                skeleton={<TableSkeleton rows={3} columns={2} />}
              >
                <ul className="space-y-2">
                  {(held ?? []).map((certification) => (
                    <li
                      key={certification.id}
                      className={`card border-l-4 p-3 ${BAND_CLASSES[expiryTone(certification.days_to_expiry)]}`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="font-semibold text-stone-800">
                            {certification.certification_name}
                          </p>
                          <p className="text-micro text-stone-500">
                            {certification.issuing_body ?? 'Issuer not recorded'}
                            {certification.certificate_no ? ` · #${certification.certificate_no}` : ''}
                          </p>
                        </div>
                        {certification.is_mandatory && <Badge tone="brand">Mandatory</Badge>}
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-2 text-micro text-stone-500">
                        <span className="tabular">Issued {formatDate(certification.issued_on)}</span>
                        <span aria-hidden="true">·</span>
                        <span className="tabular">Expires {formatDate(certification.expires_on)}</span>
                        {certification.days_to_expiry !== null && (
                          <Badge tone={expiryTone(certification.days_to_expiry)}>
                            {describeExpiry(certification.days_to_expiry)}
                          </Badge>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              </DataState>
            </div>
          </div>
        )}
      </Drawer>

      <Modal
        open={recordOpen}
        onClose={() => setRecordOpen(false)}
        title="Record certification"
        description="Files a certification against an employee's profile so it joins the expiry tracker."
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setRecordOpen(false)}
              disabled={recordBusy}
            >
              Cancel
            </button>
            <button
              type="submit"
              form="certification-form"
              className="btn-primary"
              disabled={recordBusy}
            >
              {recordBusy ? 'Saving…' : 'Record certification'}
            </button>
          </>
        }
      >
        <form id="certification-form" className="space-y-4" onSubmit={submitCertification}>
          <Select
            label="Employee"
            required
            placeholder="Select employee"
            options={employeeOptions}
            value={form.employee_id}
            onChange={(event) =>
              setForm((current) => ({ ...current, employee_id: event.target.value }))
            }
          />
          <TextInput
            label="Certification name"
            required
            value={form.certification_name}
            onChange={(event) =>
              setForm((current) => ({ ...current, certification_name: event.target.value }))
            }
          />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <TextInput
              label="Issuing body"
              value={form.issuing_body}
              onChange={(event) =>
                setForm((current) => ({ ...current, issuing_body: event.target.value }))
              }
            />
            <TextInput
              label="Certificate number"
              value={form.certificate_no}
              onChange={(event) =>
                setForm((current) => ({ ...current, certificate_no: event.target.value }))
              }
            />
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <TextInput
              label="Issued on"
              type="date"
              value={form.issued_on}
              onChange={(event) =>
                setForm((current) => ({ ...current, issued_on: event.target.value }))
              }
            />
            <TextInput
              label="Expires on"
              type="date"
              value={form.expires_on}
              onChange={(event) =>
                setForm((current) => ({ ...current, expires_on: event.target.value }))
              }
            />
          </div>
          <Checkbox
            label="Mandatory certification"
            description="Counts toward the mandatory gap figure on the dashboard."
            checked={form.is_mandatory}
            onChange={(checked) => setForm((current) => ({ ...current, is_mandatory: checked }))}
          />
          {formError && (
            <p role="alert" className="text-meta text-red-600">
              {formError}
            </p>
          )}
        </form>
      </Modal>
    </>
  )
}

/**
 * Whole days from today until an ISO date, so a training record's `expires_on` can reuse the
 * same `describeExpiry` / `expiryTone` pair the tracker uses.
 *
 * @param iso An ISO date string.
 * @returns The day count (negative once past), or null when the date is unusable.
 */
function daysUntil(iso: string | null): number | null {
  if (!iso) return null
  const target = new Date(iso)
  if (Number.isNaN(target.getTime())) return null
  const start = new Date()
  start.setHours(0, 0, 0, 0)
  return Math.round((target.getTime() - start.getTime()) / 86_400_000)
}

import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { Badge, StatusBadge } from '@/components/Badge'
import { Modal } from '@/components/Modal'
import { FormField, Select } from '@/components/FormField'
import { StatCard } from '@/components/StatCard'
import { Tabs } from '@/components/Tabs'
import type { TabItem } from '@/components/Tabs'
import { useToast } from '@/components/Toast'
import { api, withQuery } from '@/lib/api'
import type { Page } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { formatDate, formatHours, formatMoney, formatNumber, humanise } from '@/lib/format'

interface AttendanceRecordRead {
  id: number
  employee_id: number
  employee_name: string | null
  staff_no: string | null
  work_date: string
  clock_in: string | null
  clock_out: string | null
  /** DECIMAL serialised as a string by the API — parse before arithmetic. */
  worked_hours: string
  late_minutes: number
  is_absent: boolean
  remarks: string | null
}

interface OvertimeRequestRead {
  id: number
  employee_id: number
  employee_name: string | null
  staff_no: string | null
  work_date: string
  /** DECIMAL as string. */
  hours: string
  overtime_class: string
  /** DECIMAL as string, e.g. `"1.50"`. */
  rate_multiplier: string
  /** DECIMAL as string — a per-hour rate, NOT integer cents. */
  hourly_rate: string
  /** INTEGER CENTS — always rendered through formatMoney. */
  amount: number
  status: string
  approver_id: number | null
  approver_name: string | null
  payroll_run_id: number | null
  reason: string | null
  created_at: string
}

interface EmployeeRead {
  id: number
  staff_no: string
  full_name: string
  job_title: string | null
  department_name: string | null
  status: string
}

const RECORDS_PAGE_SIZE = 20
const OVERTIME_PAGE_SIZE = 20

const OVERTIME_STATUSES = [
  { value: 'PENDING', label: 'Pending' },
  { value: 'APPROVED', label: 'Approved' },
  { value: 'REJECTED', label: 'Rejected' },
]

/** Today as `YYYY-MM-DD` in the browser's local calendar (not UTC). */
function todayIso(): string {
  const now = new Date()
  const offset = now.getTimezoneOffset() * 60_000
  return new Date(now.getTime() - offset).toISOString().slice(0, 10)
}

/** `YYYY-MM-DD` for `days` days before today, used for the default 30-day period. */
function daysAgoIso(days: number): string {
  const date = new Date()
  date.setDate(date.getDate() - days)
  const offset = date.getTimezoneOffset() * 60_000
  return new Date(date.getTime() - offset).toISOString().slice(0, 10)
}

/**
 * Render a clock timestamp as a bare `HH:mm`.
 *
 * The work date already sits in its own column, so repeating it in the clock cells would
 * be noise. A null punch renders as an em dash rather than an empty cell.
 */
function formatClock(iso: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleTimeString('en-SG', { hour: '2-digit', minute: '2-digit', hour12: false })
}

/**
 * Parse a decimal-as-string API field, falling back to `0` when the value is unusable.
 * Every DECIMAL field on this page arrives as a string, so arithmetic must go through here.
 */
function toNumber(value: string | null | undefined): number {
  if (value === null || value === undefined) return 0
  const parsed = Number.parseFloat(value)
  return Number.isNaN(parsed) ? 0 : parsed
}

/** Render a rate multiplier string such as `"1.50"` as a readable `1.5x`. */
function formatMultiplier(value: string): string {
  const parsed = Number.parseFloat(value)
  if (Number.isNaN(parsed)) return '—'
  return `${Number.isInteger(parsed) ? parsed : Number(parsed.toFixed(2))}x`
}

/** Render an hourly rate decimal string as a plain per-hour figure (it is not cents). */
function formatRate(value: string): string {
  const parsed = Number.parseFloat(value)
  if (Number.isNaN(parsed)) return '—'
  return `${parsed.toFixed(2)}/h`
}

/**
 * Attendance and overtime.
 *
 * Two views behind one tab strip: the attendance register for a chosen period (with
 * clock in / clock out for the signed-in user), and the overtime approvals queue plus the
 * full overtime history. Role gating on approve/reject is UX only — a server 403 still
 * surfaces as a toast, because hiding a button is not a security boundary.
 */
export default function Attendance() {
  const toast = useToast()
  const { user, hasRole } = useAuth()
  const canApprove = hasRole('ADMIN', 'HR_MANAGER', 'HR_EXEC', 'MANAGER')

  const [tab, setTab] = useState<'attendance' | 'overtime'>('attendance')

  // ---------------------------------------------------------------- attendance
  const [dateFrom, setDateFrom] = useState(() => daysAgoIso(30))
  const [dateTo, setDateTo] = useState(() => todayIso())
  const [employeeFilter, setEmployeeFilter] = useState('')
  const [recordsPage, setRecordsPage] = useState(1)

  // The employee directory powers the filter dropdown and is manager/HR-only on the
  // server, so an EMPLOYEE must not request it — they simply get no filter.
  const { data: employeePage } = useFetch<Page<EmployeeRead>>(
    canApprove ? '/api/employees?size=200' : null,
  )
  const employeeOptions = useMemo(
    () =>
      (employeePage?.items ?? []).map((employee) => ({
        value: employee.id,
        label: `${employee.full_name} · ${employee.staff_no}`,
      })),
    [employeePage],
  )

  const recordsPath = withQuery('/api/attendance/records', {
    employee_id: employeeFilter,
    date_from: dateFrom,
    date_to: dateTo,
    page: recordsPage,
    size: RECORDS_PAGE_SIZE,
  })
  const {
    data: records,
    loading: recordsLoading,
    error: recordsError,
    reload: reloadRecords,
  } = useFetch<Page<AttendanceRecordRead>>(recordsPath, [recordsPath])

  const rows = useMemo(() => records?.items ?? [], [records])

  // These figures cover the rows currently loaded, i.e. one page — the API returns no
  // period aggregate. They are labelled "this page" so nothing reads as a period total.
  const pageTotals = useMemo(() => {
    let hours = 0
    let late = 0
    let absent = 0
    for (const row of rows) {
      hours += toNumber(row.worked_hours)
      if (row.late_minutes > 0) late += 1
      if (row.is_absent) absent += 1
    }
    return { hours, late, absent, count: rows.length }
  }, [rows])

  const [clockRun, clockBusy] = useAction()

  /** Clock the signed-in user in; the server stamps the time, so no body is sent. */
  async function clockIn() {
    try {
      const record = await clockRun(() =>
        api.post<AttendanceRecordRead>('/api/attendance/clock-in'),
      )
      toast.success(`Clocked in at ${formatClock(record.clock_in)} on ${formatDate(record.work_date)}.`)
      reloadRecords()
    } catch (caught) {
      // A 409 ("already clocked in today") arrives as the server's own detail message.
      toast.error(errorMessage(caught))
    }
  }

  /** Clock the signed-in user out and report the worked hours the server computed. */
  async function clockOut() {
    try {
      const record = await clockRun(() =>
        api.post<AttendanceRecordRead>('/api/attendance/clock-out'),
      )
      toast.success(
        `Clocked out at ${formatClock(record.clock_out)} — ${formatHours(record.worked_hours)} worked.`,
      )
      reloadRecords()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  // ------------------------------------------------------------------ overtime
  const [pendingPage, setPendingPage] = useState(1)
  const pendingPath = withQuery('/api/attendance/overtime/pending', {
    page: pendingPage,
    size: OVERTIME_PAGE_SIZE,
  })
  const {
    data: pending,
    loading: pendingLoading,
    error: pendingError,
    reload: reloadPending,
  } = useFetch<Page<OvertimeRequestRead>>(canApprove ? pendingPath : null, [
    pendingPath,
    canApprove,
  ])

  // Kept for every role: the server scopes this to the caller's own claims unless the
  // viewer is a manager/HR user, who still sees the organisation-wide history.
  const [historyStatus, setHistoryStatus] = useState('')
  const [historyPage, setHistoryPage] = useState(1)
  const historyPath = withQuery('/api/attendance/overtime', {
    status: historyStatus,
    page: historyPage,
    size: OVERTIME_PAGE_SIZE,
  })
  const {
    data: history,
    loading: historyLoading,
    error: historyError,
    reload: reloadHistory,
  } = useFetch<Page<OvertimeRequestRead>>(historyPath, [historyPath])

  const [otRun, otBusy] = useAction()
  const [actingId, setActingId] = useState<number | null>(null)
  const [rejectId, setRejectId] = useState<number | null>(null)
  const [rejectReason, setRejectReason] = useState('')

  /** Approve one overtime claim, then refresh both the queue and the history table. */
  async function approveOvertime(id: number) {
    setActingId(id)
    try {
      await otRun(() => api.post<OvertimeRequestRead>(`/api/attendance/overtime/${id}/approve`))
      toast.success('Overtime approved.')
      reloadPending()
      reloadHistory()
    } catch (caught) {
      toast.error(errorMessage(caught))
    } finally {
      setActingId(null)
    }
  }

  /** Reject the claim held in `rejectId`, sending the captured reason. */
  async function submitReject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (rejectId === null) return
    try {
      await otRun(() =>
        api.post<OvertimeRequestRead>(`/api/attendance/overtime/${rejectId}/reject`, {
          reason: rejectReason.trim() || null,
        }),
      )
      toast.success('Overtime rejected.')
      setRejectId(null)
      reloadPending()
      reloadHistory()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  // ------------------------------------------------------------------- columns
  const recordColumns: Column<AttendanceRecordRead>[] = [
    {
      key: 'employee',
      header: 'Employee',
      render: (row) => (
        <div className="min-w-0">
          <p className="truncate font-semibold text-stone-800">
            {row.employee_name ?? `Employee #${row.employee_id}`}
          </p>
          <p className="text-micro text-stone-500">{row.staff_no ?? '—'}</p>
        </div>
      ),
      sortValue: (row) => row.employee_name ?? '',
    },
    {
      key: 'work_date',
      header: 'Date',
      render: (row) => formatDate(row.work_date),
      sortValue: (row) => row.work_date,
    },
    {
      key: 'clock_in',
      header: 'In',
      align: 'right',
      render: (row) => <span className="tabular">{formatClock(row.clock_in)}</span>,
      hideOnMobile: true,
    },
    {
      key: 'clock_out',
      header: 'Out',
      align: 'right',
      render: (row) => <span className="tabular">{formatClock(row.clock_out)}</span>,
      hideOnMobile: true,
    },
    {
      key: 'worked_hours',
      header: 'Worked',
      align: 'right',
      render: (row) => <span className="tabular">{formatHours(row.worked_hours)}</span>,
      sortValue: (row) => toNumber(row.worked_hours),
    },
    {
      key: 'flag',
      header: 'Status',
      render: (row) => {
        if (row.is_absent) return <Badge tone="danger">Absent</Badge>
        if (row.late_minutes > 0) {
          return <Badge tone="warning">{row.late_minutes} min late</Badge>
        }
        return <Badge tone="success">On time</Badge>
      },
      sortValue: (row) => (row.is_absent ? 2 : row.late_minutes > 0 ? 1 : 0),
    },
    {
      key: 'remarks',
      header: 'Remarks',
      render: (row) => <span className="text-stone-500">{row.remarks ?? '—'}</span>,
      hideOnMobile: true,
    },
  ]

  /** Shared overtime columns; the queue appends its own actions column. */
  const overtimeColumns: Column<OvertimeRequestRead>[] = [
    {
      key: 'employee',
      header: 'Employee',
      render: (row) => (
        <div className="min-w-0">
          <p className="truncate font-semibold text-stone-800">
            {row.employee_name ?? `Employee #${row.employee_id}`}
          </p>
          <p className="text-micro text-stone-500">{row.staff_no ?? '—'}</p>
        </div>
      ),
      sortValue: (row) => row.employee_name ?? '',
    },
    {
      key: 'work_date',
      header: 'Worked on',
      render: (row) => formatDate(row.work_date),
      sortValue: (row) => row.work_date,
    },
    {
      key: 'hours',
      header: 'Hours',
      align: 'right',
      render: (row) => <span className="tabular">{formatHours(row.hours)}</span>,
      sortValue: (row) => toNumber(row.hours),
    },
    {
      key: 'class',
      header: 'Class',
      render: (row) => (
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone={row.overtime_class === 'NORMAL' ? 'neutral' : 'info'}>
            {humanise(row.overtime_class)}
          </Badge>
          <span className="tabular text-micro font-semibold text-stone-600">
            {formatMultiplier(row.rate_multiplier)}
          </span>
        </div>
      ),
      hideOnMobile: true,
    },
    {
      key: 'hourly_rate',
      header: 'Hourly rate',
      align: 'right',
      render: (row) => <span className="tabular text-stone-600">{formatRate(row.hourly_rate)}</span>,
      hideOnMobile: true,
    },
    {
      key: 'amount',
      header: 'OT amount',
      align: 'right',
      render: (row) => (
        <span className="tabular font-semibold text-stone-900">{formatMoney(row.amount)}</span>
      ),
      sortValue: (row) => row.amount,
    },
  ]

  const queueColumns: Column<OvertimeRequestRead>[] = [
    ...overtimeColumns,
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (row) => {
        if (!canApprove) return <span className="text-micro text-stone-400">View only</span>
        const acting = otBusy && actingId === row.id
        return (
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className="btn-secondary px-2.5 py-1 text-micro"
              disabled={otBusy}
              onClick={() => approveOvertime(row.id)}
            >
              {acting ? 'Approving…' : 'Approve'}
            </button>
            <button
              type="button"
              className="btn-ghost px-2.5 py-1 text-micro text-red-600"
              disabled={otBusy}
              onClick={() => {
                setRejectId(row.id)
                setRejectReason('')
              }}
            >
              Reject
            </button>
          </div>
        )
      },
    },
  ]

  const historyColumns: Column<OvertimeRequestRead>[] = [
    ...overtimeColumns,
    {
      key: 'status',
      header: 'Status',
      render: (row) => (
        <div className="flex flex-col items-start gap-1">
          <StatusBadge status={row.status} />
          {row.approver_name && (
            <span className="text-micro text-stone-500">by {row.approver_name}</span>
          )}
        </div>
      ),
      sortValue: (row) => row.status,
    },
    {
      key: 'payroll_run',
      header: 'Payroll run',
      align: 'right',
      render: (row) => (
        <span className="tabular text-stone-500">
          {row.payroll_run_id === null ? '—' : `#${row.payroll_run_id}`}
        </span>
      ),
      hideOnMobile: true,
    },
  ]

  const tabs: TabItem[] = [
    { key: 'attendance', label: 'Attendance', badge: records ? formatNumber(records.total) : undefined },
    {
      key: 'overtime',
      label: canApprove ? 'Overtime approvals' : 'My overtime',
      badge: canApprove && pending ? formatNumber(pending.total) : undefined,
    },
  ]

  return (
    <>
      <PageHeader
        title="Attendance"
        description="Clock in and out, review the attendance register for a period, and decide overtime claims."
        actions={
          user?.employee_id !== null && user?.employee_id !== undefined ? (
            <>
              <button
                type="button"
                className="btn-secondary"
                disabled={clockBusy}
                onClick={clockIn}
              >
                {clockBusy ? 'Working…' : 'Clock in'}
              </button>
              <button type="button" className="btn-primary" disabled={clockBusy} onClick={clockOut}>
                {clockBusy ? 'Working…' : 'Clock out'}
              </button>
            </>
          ) : undefined
        }
      />

      <div className="mb-5">
        <Tabs
          tabs={tabs}
          active={tab}
          onChange={(key) => setTab(key === 'overtime' ? 'overtime' : 'attendance')}
        />
      </div>

      {tab === 'attendance' ? (
        <>
          <Section
            title="Period"
            description={
              canApprove
                ? "Defaults to the last 30 days. Narrow by employee to review one person's register."
                : 'Defaults to the last 30 days of your own attendance.'
            }
          >
            <div className="card grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 lg:grid-cols-3">
              <FormField label="From" htmlFor="attendance-from">
                <input
                  id="attendance-from"
                  type="date"
                  className="input tabular"
                  value={dateFrom}
                  max={dateTo}
                  onChange={(event) => {
                    setDateFrom(event.target.value)
                    setRecordsPage(1)
                  }}
                />
              </FormField>
              <FormField label="To" htmlFor="attendance-to">
                <input
                  id="attendance-to"
                  type="date"
                  className="input tabular"
                  value={dateTo}
                  min={dateFrom}
                  onChange={(event) => {
                    setDateTo(event.target.value)
                    setRecordsPage(1)
                  }}
                />
              </FormField>
              {canApprove && (
                <Select
                  label="Employee"
                  placeholder="All employees"
                  options={employeeOptions}
                  value={employeeFilter}
                  onChange={(event) => {
                    setEmployeeFilter(event.target.value)
                    setRecordsPage(1)
                  }}
                />
              )}
            </div>
          </Section>

          <Section
            title="This page at a glance"
            description="Figures below are computed from the rows currently loaded, not the whole period."
          >
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <StatCard
                label="Worked hours (this page)"
                value={formatHours(pageTotals.hours)}
                hint={`${formatNumber(pageTotals.count)} rows loaded`}
              />
              <StatCard
                label="Days late (this page)"
                value={formatNumber(pageTotals.late)}
                tone={pageTotals.late > 0 ? 'warning' : 'neutral'}
              />
              <StatCard
                label="Days absent (this page)"
                value={formatNumber(pageTotals.absent)}
                tone={pageTotals.absent > 0 ? 'danger' : 'neutral'}
              />
              <StatCard
                label="Records in period"
                value={records ? formatNumber(records.total) : '—'}
                hint="Server total for the selected range"
                tone="brand"
              />
            </div>
          </Section>

          <Section title="Attendance register">
            <DataTable
              rows={rows}
              columns={recordColumns}
              rowKey={(row) => row.id}
              loading={recordsLoading}
              error={recordsError}
              onRetry={reloadRecords}
              searchable
              searchPlaceholder="Search this page by name or staff number…"
              searchFields={(row) => `${row.employee_name ?? ''} ${row.staff_no ?? ''}`}
              emptyTitle="No attendance in this period"
              emptyDescription="Widen the date range, clear the employee filter, or clock in to create today's record."
              page={recordsPage}
              size={RECORDS_PAGE_SIZE}
              total={records?.total}
              onPageChange={setRecordsPage}
            />
          </Section>
        </>
      ) : (
        <>
          {canApprove && (
            <Section
              title="Pending overtime"
              description="Claims awaiting a decision. Approving releases the claim to the next payroll run."
            >
              <DataTable
                rows={pending?.items ?? []}
                columns={queueColumns}
                rowKey={(row) => row.id}
                loading={pendingLoading}
                error={pendingError}
                onRetry={reloadPending}
                searchable
                searchPlaceholder="Search this page by name or staff number…"
                searchFields={(row) => `${row.employee_name ?? ''} ${row.staff_no ?? ''}`}
                emptyTitle="Nothing pending"
                emptyDescription="Every overtime claim has been approved or rejected."
                page={pendingPage}
                size={OVERTIME_PAGE_SIZE}
                total={pending?.total}
                onPageChange={setPendingPage}
              />
            </Section>
          )}

          <Section
            title={canApprove ? 'Overtime history' : 'My overtime claims'}
            description={
              canApprove
                ? 'Every claim raised, with the multiplier and the amount that reaches payroll.'
                : 'Your own claims, with the multiplier and the amount that reaches payroll.'
            }
            actions={
              <div className="w-48">
                <Select
                  label="Status"
                  placeholder="All statuses"
                  options={OVERTIME_STATUSES}
                  value={historyStatus}
                  onChange={(event) => {
                    setHistoryStatus(event.target.value)
                    setHistoryPage(1)
                  }}
                />
              </div>
            }
          >
            <DataTable
              rows={history?.items ?? []}
              columns={historyColumns}
              rowKey={(row) => row.id}
              loading={historyLoading}
              error={historyError}
              onRetry={reloadHistory}
              searchable
              searchPlaceholder="Search this page by name or staff number…"
              searchFields={(row) => `${row.employee_name ?? ''} ${row.staff_no ?? ''}`}
              emptyTitle="No overtime claims"
              emptyDescription="Nothing matches this status filter."
              page={historyPage}
              size={OVERTIME_PAGE_SIZE}
              total={history?.total}
              onPageChange={setHistoryPage}
            />
          </Section>
        </>
      )}

      <Modal
        open={rejectId !== null}
        onClose={() => setRejectId(null)}
        title="Reject overtime claim"
        description="The reason is recorded against the claim and shown to the employee."
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setRejectId(null)}
              disabled={otBusy}
            >
              Cancel
            </button>
            <button type="submit" form="overtime-reject-form" className="btn-danger" disabled={otBusy}>
              {otBusy ? 'Rejecting…' : 'Reject claim'}
            </button>
          </>
        }
      >
        <form id="overtime-reject-form" onSubmit={submitReject}>
          <FormField label="Reason" hint="Optional, but a rejected claim without a reason invites a re-submission." htmlFor="overtime-reject-reason">
            <textarea
              id="overtime-reject-reason"
              rows={3}
              className="input resize-y"
              value={rejectReason}
              onChange={(event) => setRejectReason(event.target.value)}
            />
          </FormField>
        </form>
      </Modal>
    </>
  )
}

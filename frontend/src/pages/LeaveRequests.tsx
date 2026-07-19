import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { StatusBadge } from '@/components/Badge'
import type { Column } from '@/components/DataTable'
import { DataTable } from '@/components/DataTable'
import { Checkbox, Select, TextArea, TextInput } from '@/components/FormField'
import { Modal } from '@/components/Modal'
import { PageHeader, Section } from '@/components/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '@/components/States'
import { SegmentedControl } from '@/components/Tabs'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { formatDate, formatDays } from '@/lib/format'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'

interface LeaveType {
  id: number
  name: string
  code: string
  requires_attachment: boolean
  is_paid: boolean
}

interface LeaveRequest {
  id: number
  employee_id: number
  employee_name: string
  leave_type_id: number
  leave_type_name: string
  start_date: string
  end_date: string
  is_half_day: boolean
  days_requested: string
  reason: string | null
  status: string
  approver_name: string | null
  decision_reason: string | null
  created_at: string
}

interface CalendarEntry {
  employee_id: number
  employee_name: string
  leave_type_name: string
  start_date: string
  end_date: string
  is_half_day: boolean
  status: string
}

function monthKey(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`
}

/** Build a Monday-first day grid for the given YYYY-MM month, padded with leading blanks. */
function buildCalendarDays(month: string): (Date | null)[] {
  const [year, monthNum] = month.split('-').map(Number)
  const first = new Date(year, monthNum - 1, 1)
  const daysInMonth = new Date(year, monthNum, 0).getDate()
  const leading = (first.getDay() + 6) % 7 // Monday = 0
  const cells: (Date | null)[] = Array.from({ length: leading }, () => null)
  for (let day = 1; day <= daysInMonth; day += 1) {
    cells.push(new Date(year, monthNum - 1, day))
  }
  return cells
}

export default function LeaveRequests() {
  const { user, hasRole } = useAuth()
  const toast = useToast()
  const canApprove = hasRole('MANAGER', 'HR_MANAGER', 'HR_EXEC', 'ADMIN')

  const [tab, setTab] = useState<'mine' | 'approvals'>('mine')
  const [applyOpen, setApplyOpen] = useState(false)
  const [decision, setDecision] = useState<{ request: LeaveRequest; action: 'approve' | 'reject' } | null>(null)
  const [cancelTarget, setCancelTarget] = useState<LeaveRequest | null>(null)
  const [decisionReason, setDecisionReason] = useState('')

  const [leaveTypeId, setLeaveTypeId] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [isHalfDay, setIsHalfDay] = useState(false)
  const [reason, setReason] = useState('')
  const [formError, setFormError] = useState<string | null>(null)

  const [calendarMonth, setCalendarMonth] = useState(monthKey(new Date()))

  const [run, busy] = useAction()

  const { data: typesPage } = useFetch<Page<LeaveType>>('/api/leave/types?size=200')
  const leaveTypes = typesPage?.items ?? []

  const {
    data: requestsPage,
    loading: requestsLoading,
    error: requestsError,
    reload: reloadRequests,
  } = useFetch<Page<LeaveRequest>>('/api/leave/requests?size=200')
  const requests = requestsPage?.items ?? []

  const {
    data: calendarEntries,
    loading: calendarLoading,
    error: calendarError,
  } = useFetch<CalendarEntry[]>(`/api/leave/calendar?month=${calendarMonth}`, [calendarMonth])

  const myRequests = useMemo(
    () => requests.filter((request) => request.employee_id === user?.employee_id),
    [requests, user],
  )
  const approvalsQueue = useMemo(
    () => requests.filter((request) => request.status === 'PENDING' && request.employee_id !== user?.employee_id),
    [requests, user],
  )

  function openApply() {
    setLeaveTypeId('')
    setStartDate('')
    setEndDate('')
    setIsHalfDay(false)
    setReason('')
    setFormError(null)
    setApplyOpen(true)
  }

  async function handleApply(event: FormEvent) {
    event.preventDefault()
    setFormError(null)
    if (!leaveTypeId || !startDate || !endDate) {
      setFormError('Leave type, start date and end date are required.')
      return
    }
    try {
      await run(() =>
        api.post('/api/leave/requests', {
          leave_type_id: Number(leaveTypeId),
          start_date: startDate,
          end_date: endDate,
          is_half_day: isHalfDay,
          reason: reason.trim() || null,
        }),
      )
      toast.success('Leave request submitted')
      setApplyOpen(false)
      reloadRequests()
    } catch (caught) {
      setFormError(errorMessage(caught))
    }
  }

  async function submitDecision() {
    if (!decision) return
    try {
      await run(() =>
        api.post(`/api/leave/requests/${decision.request.id}/${decision.action}`, {
          reason: decisionReason.trim() || null,
        }),
      )
      toast.success(decision.action === 'approve' ? 'Leave request approved' : 'Leave request rejected')
      setDecision(null)
      setDecisionReason('')
      reloadRequests()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  async function confirmCancel() {
    if (!cancelTarget) return
    try {
      await run(() => api.post(`/api/leave/requests/${cancelTarget.id}/cancel`, { reason: null }))
      toast.success('Leave request cancelled')
      setCancelTarget(null)
      reloadRequests()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  const myColumns: Column<LeaveRequest>[] = [
    { key: 'type', header: 'Leave type', sortValue: (row) => row.leave_type_name, render: (row) => row.leave_type_name },
    {
      key: 'dates',
      header: 'Dates',
      sortValue: (row) => row.start_date,
      render: (row) => (
        <span>
          {formatDate(row.start_date)} – {formatDate(row.end_date)}
          {row.is_half_day && <span className="ml-1 text-meta text-stone-500">(half day)</span>}
        </span>
      ),
    },
    {
      key: 'days',
      header: 'Days',
      align: 'right',
      sortValue: (row) => Number.parseFloat(row.days_requested),
      render: (row) => <span className="tabular">{formatDays(row.days_requested)}</span>,
    },
    { key: 'status', header: 'Status', sortValue: (row) => row.status, render: (row) => <StatusBadge status={row.status} /> },
    { key: 'reason', header: 'Reason', hideOnMobile: true, render: (row) => row.reason ?? '—' },
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (row) =>
        row.status === 'PENDING' || row.status === 'APPROVED' ? (
          <button
            type="button"
            className="btn-ghost px-2 py-1"
            onClick={(event) => {
              event.stopPropagation()
              setCancelTarget(row)
            }}
          >
            Cancel
          </button>
        ) : null,
    },
  ]

  const approvalColumns: Column<LeaveRequest>[] = [
    { key: 'employee', header: 'Employee', sortValue: (row) => row.employee_name, render: (row) => row.employee_name },
    { key: 'type', header: 'Leave type', sortValue: (row) => row.leave_type_name, render: (row) => row.leave_type_name },
    {
      key: 'dates',
      header: 'Dates',
      sortValue: (row) => row.start_date,
      render: (row) => (
        <span>
          {formatDate(row.start_date)} – {formatDate(row.end_date)}
        </span>
      ),
    },
    {
      key: 'days',
      header: 'Days',
      align: 'right',
      sortValue: (row) => Number.parseFloat(row.days_requested),
      render: (row) => <span className="tabular">{formatDays(row.days_requested)}</span>,
    },
    { key: 'reason', header: 'Reason', hideOnMobile: true, render: (row) => row.reason ?? '—' },
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (row) => (
        <div className="flex justify-end gap-1.5" onClick={(event) => event.stopPropagation()}>
          <button
            type="button"
            className="btn-secondary px-2.5 py-1"
            onClick={() => {
              setDecision({ request: row, action: 'reject' })
              setDecisionReason('')
            }}
          >
            Reject
          </button>
          <button
            type="button"
            className="btn-primary px-2.5 py-1"
            onClick={() => {
              setDecision({ request: row, action: 'approve' })
              setDecisionReason('')
            }}
          >
            Approve
          </button>
        </div>
      ),
    },
  ]

  const calendarDays = buildCalendarDays(calendarMonth)
  const entriesByDay = useMemo(() => {
    const map = new Map<string, CalendarEntry[]>()
    for (const entry of calendarEntries ?? []) {
      let cursor = new Date(entry.start_date)
      const end = new Date(entry.end_date)
      while (cursor <= end) {
        const key = cursor.toISOString().slice(0, 10)
        const list = map.get(key) ?? []
        list.push(entry)
        map.set(key, list)
        cursor = new Date(cursor.getFullYear(), cursor.getMonth(), cursor.getDate() + 1)
      }
    }
    return map
  }, [calendarEntries])

  function shiftMonth(delta: number) {
    const [year, monthNum] = calendarMonth.split('-').map(Number)
    const next = new Date(year, monthNum - 1 + delta, 1)
    setCalendarMonth(monthKey(next))
  }

  return (
    <>
      <PageHeader
        title="Leave requests"
        description="Apply for leave and, if you approve leave, review the queue awaiting your decision."
        actions={
          <button type="button" className="btn-primary" onClick={openApply}>
            Apply for leave
          </button>
        }
      />

      {canApprove ? (
        <div className="mb-4">
          <SegmentedControl
            value={tab}
            onChange={(value) => setTab(value as 'mine' | 'approvals')}
            options={[
              { value: 'mine', label: 'My requests' },
              { value: 'approvals', label: `Approvals queue${approvalsQueue.length > 0 ? ` (${approvalsQueue.length})` : ''}` },
            ]}
          />
        </div>
      ) : null}

      {tab === 'mine' || !canApprove ? (
        <DataTable
          rows={myRequests}
          columns={myColumns}
          rowKey={(row) => row.id}
          loading={requestsLoading}
          error={requestsError}
          onRetry={reloadRequests}
          emptyTitle="No leave requests yet"
          emptyDescription="Apply for leave using the button above."
        />
      ) : (
        <DataTable
          rows={approvalsQueue}
          columns={approvalColumns}
          rowKey={(row) => row.id}
          loading={requestsLoading}
          error={requestsError}
          onRetry={reloadRequests}
          emptyTitle="Nothing awaiting your decision"
          emptyDescription="Pending leave requests from your team will appear here."
        />
      )}

      <Section
        title="Team leave calendar"
        actions={
          <div className="flex items-center gap-2">
            <button type="button" className="btn-ghost px-2 py-1" aria-label="Previous month" onClick={() => shiftMonth(-1)}>
              ‹
            </button>
            <span className="tabular text-meta font-semibold text-stone-700">{calendarMonth}</span>
            <button type="button" className="btn-ghost px-2 py-1" aria-label="Next month" onClick={() => shiftMonth(1)}>
              ›
            </button>
          </div>
        }
      >
        <div className="card p-3">
          {calendarLoading ? (
            <LoadingBlock label="Loading calendar" />
          ) : calendarError ? (
            <ErrorState detail={calendarError} />
          ) : (calendarEntries ?? []).length === 0 ? (
            <EmptyState title="No leave this month" description="No team leave overlaps this calendar month." />
          ) : (
            <div className="grid grid-cols-7 gap-1 text-micro">
              {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((label) => (
                <div key={label} className="px-1 pb-1 text-center font-semibold uppercase text-stone-400">
                  {label}
                </div>
              ))}
              {calendarDays.map((date, index) => {
                if (!date) return <div key={`blank-${index}`} className="min-h-[4.5rem] rounded-lg bg-stone-50/40" />
                const key = date.toISOString().slice(0, 10)
                const entries = entriesByDay.get(key) ?? []
                return (
                  <div key={key} className="min-h-[4.5rem] rounded-lg border border-stone-100 p-1">
                    <p className="tabular text-meta font-semibold text-stone-600">{date.getDate()}</p>
                    <div className="mt-1 flex flex-col gap-0.5">
                      {entries.slice(0, 2).map((entry, entryIndex) => (
                        <span
                          key={entryIndex}
                          title={`${entry.employee_name} — ${entry.leave_type_name} (${entry.status})`}
                          className={`truncate rounded px-1 py-0.5 text-micro ${
                            entry.status === 'APPROVED' ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'
                          }`}
                        >
                          {entry.employee_name}
                        </span>
                      ))}
                      {entries.length > 2 && (
                        <span className="text-micro text-stone-400">+{entries.length - 2} more</span>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </Section>

      <Modal
        open={applyOpen}
        onClose={() => setApplyOpen(false)}
        title="Apply for leave"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setApplyOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" form="apply-leave-form" className="btn-primary" disabled={busy}>
              {busy ? 'Submitting…' : 'Submit request'}
            </button>
          </>
        }
      >
        <form id="apply-leave-form" onSubmit={handleApply} className="flex flex-col gap-4">
          <Select
            label="Leave type"
            required
            placeholder="Choose a leave type"
            value={leaveTypeId}
            onChange={(event) => setLeaveTypeId(event.target.value)}
            options={leaveTypes.map((type) => ({ value: type.id, label: type.name }))}
          />
          <div className="grid grid-cols-2 gap-3">
            <TextInput
              label="Start date"
              type="date"
              required
              value={startDate}
              onChange={(event) => setStartDate(event.target.value)}
            />
            <TextInput
              label="End date"
              type="date"
              required
              value={endDate}
              onChange={(event) => setEndDate(event.target.value)}
            />
          </div>
          <Checkbox label="Half day" checked={isHalfDay} onChange={setIsHalfDay} />
          <TextArea label="Reason" value={reason} onChange={(event) => setReason(event.target.value)} />
          {formError && (
            <p className="text-meta text-red-600" role="alert">
              {formError}
            </p>
          )}
        </form>
      </Modal>

      <Modal
        open={decision !== null}
        onClose={() => setDecision(null)}
        title={decision?.action === 'approve' ? 'Approve leave request' : 'Reject leave request'}
        description={decision ? `${decision.request.employee_name} — ${decision.request.leave_type_name}` : undefined}
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setDecision(null)} disabled={busy}>
              Cancel
            </button>
            <button
              type="button"
              className={decision?.action === 'approve' ? 'btn-primary' : 'btn-danger'}
              onClick={submitDecision}
              disabled={busy}
            >
              {busy ? 'Working…' : decision?.action === 'approve' ? 'Approve' : 'Reject'}
            </button>
          </>
        }
      >
        <TextArea
          label="Reason"
          hint={decision?.action === 'reject' ? 'Explain why so the employee understands the decision.' : 'Optional note'}
          value={decisionReason}
          onChange={(event) => setDecisionReason(event.target.value)}
        />
      </Modal>

      <Modal
        open={cancelTarget !== null}
        onClose={() => setCancelTarget(null)}
        title="Cancel leave request"
        size="sm"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setCancelTarget(null)} disabled={busy}>
              Keep request
            </button>
            <button type="button" className="btn-danger" onClick={confirmCancel} disabled={busy}>
              {busy ? 'Cancelling…' : 'Cancel request'}
            </button>
          </>
        }
      >
        <p className="text-body text-stone-600">
          Cancel the {cancelTarget?.leave_type_name} request for {cancelTarget && formatDate(cancelTarget.start_date)}–
          {cancelTarget && formatDate(cancelTarget.end_date)}?
        </p>
      </Modal>
    </>
  )
}

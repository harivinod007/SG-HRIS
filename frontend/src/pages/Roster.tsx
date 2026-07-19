import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { Badge } from '@/components/Badge'
import { FormField, Select, TextInput } from '@/components/FormField'
import { Modal } from '@/components/Modal'
import { PageHeader, Section } from '@/components/PageHeader'
import { StatCard } from '@/components/StatCard'
import { DataState, TableSkeleton } from '@/components/States'
import { useToast } from '@/components/Toast'
import { api, withQuery } from '@/lib/api'
import type { Page } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { formatDate, formatHours, formatNumber } from '@/lib/format'

/** One day column for one employee, as returned inside a roster week row. */
interface RosterDayCell {
  date: string
  assignment_id: number | null
  shift_id: number | null
  shift_code: string | null
  scheduled_hours: string | null
  notes: string | null
}

/** One employee's line across the seven days of the roster week. */
interface RosterWeekRow {
  employee_id: number
  staff_no: string
  employee_name: string
  days: RosterDayCell[]
}

/** `GET /api/attendance/roster` payload. */
interface RosterWeekRead {
  week_start: string
  week_end: string
  rows: RosterWeekRow[]
}

/** `GET /api/attendance/shifts` item. */
interface ShiftRead {
  id: number
  name: string
  code: string
  start_time: string
  end_time: string
  break_minutes: number
  is_active: boolean
  crosses_midnight: boolean
}

/** `GET /api/departments` item. */
interface DepartmentRead {
  id: number
  name: string
  code: string
}

/** `GET /api/employees` item (only the fields this page renders). */
interface EmployeeRead {
  id: number
  staff_no: string
  full_name: string
  job_title: string | null
  department_name: string | null
  status: string
}

const DAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] as const

/**
 * Format a Date as a local `YYYY-MM-DD` string.
 *
 * `Date.toISOString()` is deliberately avoided: it converts to UTC first, which shifts the
 * date by a day for any timezone east of Greenwich (Singapore included) and would make the
 * week navigation land on the wrong Monday.
 *
 * @param date The date to render.
 * @returns The local calendar date as `YYYY-MM-DD`.
 */
function toIsoDate(date: Date): string {
  const year = date.getFullYear()
  const month = `${date.getMonth() + 1}`.padStart(2, '0')
  const day = `${date.getDate()}`.padStart(2, '0')
  return `${year}-${month}-${day}`
}

/**
 * Resolve the Monday that starts the ISO week containing `date`.
 *
 * JavaScript's `getDay()` is Sunday-based (0 = Sunday), while the roster week is
 * Monday-based, so Sunday must walk back six days rather than forward one.
 *
 * @param date Any day inside the wanted week.
 * @returns The Monday of that week as a local `YYYY-MM-DD` string.
 */
function mondayOf(date: Date): string {
  const local = new Date(date.getFullYear(), date.getMonth(), date.getDate())
  const weekday = local.getDay()
  const offset = weekday === 0 ? -6 : 1 - weekday
  local.setDate(local.getDate() + offset)
  return toIsoDate(local)
}

/**
 * Shift a `YYYY-MM-DD` string by a whole number of days, staying in local time.
 *
 * @param iso The starting calendar date.
 * @param days Days to add; negative walks backwards.
 * @returns The shifted calendar date as `YYYY-MM-DD`.
 */
function addDays(iso: string, days: number): string {
  const date = new Date(`${iso}T00:00:00`)
  date.setDate(date.getDate() + days)
  return toIsoDate(date)
}

/** Key used to address a single employee/date square of the grid. */
function cellKey(employeeId: number, date: string): string {
  return `${employeeId}|${date}`
}

/**
 * Group an employee's day cells by calendar date.
 *
 * The API is expected to return at most one cell per date, but this page never assumes it:
 * a server that returns two assignments for the same employee and date must render as a
 * visible clash rather than one row silently overwriting the other. Grouping (instead of
 * indexing by position) is what makes that detection possible.
 *
 * @param days The `days` array of a roster week row.
 * @returns A map of `YYYY-MM-DD` to every cell the server returned for that date.
 */
function groupDaysByDate(days: RosterDayCell[]): Map<string, RosterDayCell[]> {
  const grouped = new Map<string, RosterDayCell[]>()
  for (const day of days) {
    const existing = grouped.get(day.date)
    if (existing) existing.push(day)
    else grouped.set(day.date, [day])
  }
  return grouped
}

/**
 * Find every employee/date square holding more than one real assignment.
 *
 * A square only counts as a clash when at least two cells carry an `assignment_id` — a
 * duplicate empty placeholder is padding, not a double booking.
 *
 * @param rows The fetched roster week rows.
 * @returns The set of `employeeId|date` keys that are double booked.
 */
function detectConflicts(rows: RosterWeekRow[]): Set<string> {
  const conflicts = new Set<string>()
  for (const row of rows) {
    for (const [date, cells] of groupDaysByDate(row.days)) {
      const assigned = cells.filter((cell) => cell.assignment_id !== null)
      if (assigned.length > 1) conflicts.add(cellKey(row.employee_id, date))
    }
  }
  return conflicts
}

/** Render `HH:MM:SS` as `HH:MM`; anything unparseable falls through untouched. */
function shortTime(time: string): string {
  return time.length >= 5 ? time.slice(0, 5) : time
}

/**
 * The weekly shift roster.
 *
 * Employees run down the rows and the seven days of the selected week run across the
 * columns, built from `GET /api/attendance/roster`. Clicking an empty square opens a modal
 * preloaded with that employee and date; the resulting `POST /api/attendance/roster` can be
 * rejected with a 409 when the employee is already rostered that day, and the server's
 * `detail` is surfaced verbatim both as a toast and as inline text inside the modal.
 *
 * @returns The roster page element.
 */
export default function Roster() {
  const toast = useToast()
  const { hasRole } = useAuth()

  const [week, setWeek] = useState(() => mondayOf(new Date()))
  const [departmentId, setDepartmentId] = useState('')

  const rosterPath = withQuery('/api/attendance/roster', {
    week,
    department_id: departmentId || undefined,
  })
  const {
    data: roster,
    loading: rosterLoading,
    error: rosterError,
    reload: reloadRoster,
  } = useFetch<RosterWeekRead>(rosterPath, [rosterPath])

  const shiftsPath = withQuery('/api/attendance/shifts', { active_only: true, page: 1, size: 100 })
  const {
    data: shiftPage,
    loading: shiftsLoading,
    error: shiftsError,
    reload: reloadShifts,
  } = useFetch<Page<ShiftRead>>(shiftsPath, [shiftsPath])

  const employeesPath = withQuery('/api/employees', {
    department_id: departmentId || undefined,
    page: 1,
    size: 200,
  })
  const {
    data: employeePage,
    loading: employeesLoading,
    error: employeesError,
    reload: reloadEmployees,
  } = useFetch<Page<EmployeeRead>>(employeesPath, [employeesPath])

  const { data: departments } = useFetch<DepartmentRead[]>('/api/departments')

  const canAssign = hasRole('ADMIN', 'HR_MANAGER', 'HR_EXEC', 'MANAGER')

  const rows = useMemo(() => roster?.rows ?? [], [roster])
  const shifts = useMemo(() => shiftPage?.items ?? [], [shiftPage])
  const employees = useMemo(() => employeePage?.items ?? [], [employeePage])

  // The grid is always driven by the locally computed Monday so the seven columns exist
  // even before the first response lands (and while an error state is showing).
  const weekStart = roster?.week_start ?? week
  const weekEnd = roster?.week_end ?? addDays(week, 6)
  const weekDates = useMemo(
    () => Array.from({ length: 7 }, (_, index) => addDays(weekStart, index)),
    [weekStart],
  )

  const conflicts = useMemo(() => detectConflicts(rows), [rows])

  /** Per-row lookup of date -> cells, computed once per fetch rather than per render cell. */
  const rowIndex = useMemo(
    () => new Map(rows.map((row) => [row.employee_id, groupDaysByDate(row.days)])),
    [rows],
  )

  const coverage = useMemo(() => {
    let assigned = 0
    let rostered = 0
    for (const row of rows) {
      const rowAssigned = row.days.filter((day) => day.assignment_id !== null).length
      assigned += rowAssigned
      if (rowAssigned > 0) rostered += 1
    }
    const total = rows.length * weekDates.length
    return { assigned, unassigned: Math.max(0, total - assigned), rostered, total }
  }, [rows, weekDates.length])

  const departmentOptions = useMemo(
    () => (departments ?? []).map((department) => ({ value: department.id, label: department.name })),
    [departments],
  )
  const shiftOptions = useMemo(
    () =>
      shifts.map((shift) => ({
        value: shift.id,
        label: `${shift.code} · ${shift.name} (${shortTime(shift.start_time)}–${shortTime(shift.end_time)})`,
      })),
    [shifts],
  )
  const employeeOptions = useMemo(
    () =>
      employees.map((employee) => ({
        value: employee.id,
        label: `${employee.full_name} (${employee.staff_no})`,
      })),
    [employees],
  )

  const [assignOpen, setAssignOpen] = useState(false)
  const [assignEmployeeId, setAssignEmployeeId] = useState('')
  const [assignEmployeeName, setAssignEmployeeName] = useState('')
  const [assignDate, setAssignDate] = useState(week)
  const [assignShiftId, setAssignShiftId] = useState('')
  const [assignNotes, setAssignNotes] = useState('')
  const [assignError, setAssignError] = useState<string | null>(null)
  const [run, busy] = useAction()

  function openAssign(employeeId?: number, employeeName?: string, date?: string) {
    setAssignEmployeeId(employeeId === undefined ? '' : String(employeeId))
    setAssignEmployeeName(employeeName ?? '')
    setAssignDate(date ?? weekDates[0] ?? week)
    setAssignShiftId('')
    setAssignNotes('')
    setAssignError(null)
    setAssignOpen(true)
  }

  /**
   * Post the roster assignment and translate every failure into something the user can see.
   *
   * A double booking comes back as HTTP 409 and a validation problem as 422; both carry a
   * human-written `detail` which is shown verbatim in the modal AND as an error toast, so a
   * rejected assignment can never look like a silent no-op. A 403 from role enforcement
   * takes the same path.
   */
  async function submitAssign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setAssignError(null)

    if (!assignEmployeeId || !assignShiftId || !assignDate) {
      const message = 'Choose an employee, a date and a shift.'
      setAssignError(message)
      toast.error(message)
      return
    }

    try {
      await run(() =>
        api.post('/api/attendance/roster', {
          employee_id: Number(assignEmployeeId),
          shift_id: Number(assignShiftId),
          roster_date: assignDate,
          notes: assignNotes.trim() ? assignNotes.trim() : null,
        }),
      )
      toast.success('Shift assigned.')
      setAssignOpen(false)
      reloadRoster()
    } catch (caught) {
      const message = errorMessage(caught)
      setAssignError(message)
      toast.error(message)
    }
  }

  const rangeLabel = `${formatDate(weekStart)} – ${formatDate(weekEnd)}`

  return (
    <>
      <PageHeader
        title="Roster"
        description="The weekly shift roster. Employees run down the rows, the seven days of the week across the columns."
        actions={
          canAssign && (
            <button type="button" className="btn-primary" onClick={() => openAssign()}>
              Assign shift
            </button>
          )
        }
      />

      {/* Week navigation and department filter. The week is always a local Monday. */}
      <div className="mb-5 flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            className="btn-secondary px-2.5 py-1.5"
            aria-label="Show the previous week"
            onClick={() => setWeek((current) => addDays(current, -7))}
          >
            ← Prev
          </button>
          <button
            type="button"
            className="btn-ghost px-2.5 py-1.5"
            onClick={() => setWeek(mondayOf(new Date()))}
          >
            This week
          </button>
          <button
            type="button"
            className="btn-secondary px-2.5 py-1.5"
            aria-label="Show the next week"
            onClick={() => setWeek((current) => addDays(current, 7))}
          >
            Next →
          </button>
        </div>
        <p className="tabular text-meta font-semibold text-stone-700" aria-live="polite">
          {rangeLabel}
        </p>
        <div className="ml-auto w-full sm:w-56">
          <Select
            label="Department"
            placeholder="All departments"
            options={departmentOptions}
            value={departmentId}
            onChange={(event) => setDepartmentId(event.target.value)}
          />
        </div>
      </div>

      {/* Coverage tiles, derived entirely from the fetched week. */}
      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard
          label="Assigned shifts"
          value={formatNumber(coverage.assigned)}
          hint={`of ${formatNumber(coverage.total)} squares`}
          tone="brand"
        />
        <StatCard label="Unassigned squares" value={formatNumber(coverage.unassigned)} tone="warning" />
        <StatCard
          label="Employees rostered"
          value={formatNumber(coverage.rostered)}
          hint={`of ${formatNumber(rows.length)} listed`}
          tone="success"
        />
        <StatCard
          label="Clashes detected"
          value={formatNumber(conflicts.size)}
          hint={conflicts.size > 0 ? 'Double bookings need resolving' : 'No double bookings'}
          tone={conflicts.size > 0 ? 'danger' : 'neutral'}
        />
      </div>

      <Section title="Weekly grid" description={rangeLabel}>
        <DataState
          loading={rosterLoading}
          error={rosterError}
          onRetry={reloadRoster}
          isEmpty={rows.length === 0}
          emptyTitle="Nobody to roster this week"
          emptyDescription="No employees matched this department filter, so there is nothing to schedule for this week."
          skeleton={<TableSkeleton rows={8} columns={8} />}
        >
          <div className="card overflow-x-auto">
            <table className="w-full min-w-[46rem] border-collapse">
              <caption className="sr-only">
                Shift roster for {rangeLabel}, employees by day
              </caption>
              <thead>
                <tr className="border-b border-stone-200 bg-stone-50/60">
                  <th scope="col" className="th min-w-[11rem] text-left">
                    Employee
                  </th>
                  {weekDates.map((date, index) => (
                    <th key={date} scope="col" className="th min-w-[5.5rem] text-center">
                      <span className="block">{DAY_LABELS[index]}</span>
                      <span className="tabular block font-normal normal-case text-stone-400">
                        {formatDate(date).slice(0, 6)}
                      </span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {rows.map((row) => {
                  const byDate = rowIndex.get(row.employee_id)
                  const rowHasConflict = weekDates.some((date) =>
                    conflicts.has(cellKey(row.employee_id, date)),
                  )
                  return (
                    <tr key={row.employee_id} className={rowHasConflict ? 'bg-red-50/40' : undefined}>
                      <th scope="row" className="td text-left align-top">
                        <span className="block font-semibold text-stone-800">{row.employee_name}</span>
                        <span className="tabular block text-micro font-normal text-stone-400">
                          {row.staff_no}
                        </span>
                        {rowHasConflict && (
                          <Badge tone="danger" className="mt-1">
                            Clash
                          </Badge>
                        )}
                      </th>
                      {weekDates.map((date) => {
                        const cells = byDate?.get(date) ?? []
                        const assigned = cells.filter((cell) => cell.assignment_id !== null)
                        const conflicted = conflicts.has(cellKey(row.employee_id, date))

                        if (assigned.length === 0) {
                          return (
                            <td key={date} className="td text-center align-middle">
                              {canAssign ? (
                                <button
                                  type="button"
                                  className="rounded-full px-2 py-0.5 text-micro text-stone-300 transition-colors hover:bg-brand-50 hover:text-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-500/40"
                                  aria-label={`Assign a shift to ${row.employee_name} on ${formatDate(date)}`}
                                  onClick={() => openAssign(row.employee_id, row.employee_name, date)}
                                >
                                  + Assign
                                </button>
                              ) : (
                                <span className="text-micro text-stone-300" aria-label="Not rostered">
                                  —
                                </span>
                              )}
                            </td>
                          )
                        }

                        return (
                          <td
                            key={date}
                            className={`td align-middle ${conflicted ? 'bg-red-50 ring-1 ring-inset ring-red-300' : ''}`}
                            aria-label={
                              conflicted
                                ? `Conflict: ${row.employee_name} has ${assigned.length} shifts on ${formatDate(date)}`
                                : undefined
                            }
                          >
                            <div className="flex flex-col items-center gap-1">
                              {assigned.map((cell) => (
                                <span
                                  key={cell.assignment_id ?? `${cell.shift_id}-${cell.date}`}
                                  title={cell.notes ?? `${cell.shift_code ?? 'Shift'} on ${formatDate(cell.date)}`}
                                  className={`tabular inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-micro font-semibold ring-1 ring-inset ${
                                    conflicted
                                      ? 'bg-red-100 text-red-700 ring-red-300'
                                      : 'bg-brand-50 text-brand-700 ring-brand-200'
                                  }`}
                                >
                                  {cell.shift_code ?? '—'}
                                  <span className="font-normal text-stone-500">
                                    {formatHours(cell.scheduled_hours)}
                                  </span>
                                </span>
                              ))}
                              {conflicted && <Badge tone="danger">Double booked</Badge>}
                            </div>
                          </td>
                        )
                      })}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {conflicts.size > 0 && (
            <p role="alert" className="mt-2 text-meta text-red-600">
              {formatNumber(conflicts.size)} square{conflicts.size === 1 ? '' : 's'} hold more than one
              assignment for the same employee on the same date. Remove the duplicate before payroll
              picks up the week.
            </p>
          )}
        </DataState>
      </Section>

      <Section
        title="Shift catalogue"
        description="The active shift patterns available when assigning a square."
      >
        <DataState
          loading={shiftsLoading}
          error={shiftsError}
          onRetry={reloadShifts}
          isEmpty={shifts.length === 0}
          emptyTitle="No active shifts"
          emptyDescription="Shift patterns must exist before employees can be rostered."
          skeleton={<TableSkeleton rows={4} columns={4} />}
        >
          <div className="card overflow-x-auto">
            <table className="w-full min-w-[34rem] border-collapse">
              <thead>
                <tr className="border-b border-stone-200 bg-stone-50/60">
                  <th scope="col" className="th text-left">
                    Code
                  </th>
                  <th scope="col" className="th text-left">
                    Name
                  </th>
                  <th scope="col" className="th text-left">
                    Window
                  </th>
                  <th scope="col" className="th text-right">
                    Break
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {shifts.map((shift) => (
                  <tr key={shift.id}>
                    <td className="td">
                      <span className="tabular font-semibold text-stone-800">{shift.code}</span>
                    </td>
                    <td className="td text-stone-700">{shift.name}</td>
                    <td className="td">
                      <span className="tabular text-stone-700">
                        {shortTime(shift.start_time)}–{shortTime(shift.end_time)}
                      </span>
                      {shift.crosses_midnight && (
                        <Badge tone="info" className="ml-2">
                          Overnight
                        </Badge>
                      )}
                    </td>
                    <td className="td tabular text-right text-stone-600">
                      {formatNumber(shift.break_minutes)} min
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </DataState>
      </Section>

      <Modal
        open={assignOpen}
        onClose={() => setAssignOpen(false)}
        title="Assign shift"
        description="Rostering the same employee twice on one date is rejected by the server as a conflict."
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setAssignOpen(false)}
              disabled={busy}
            >
              Cancel
            </button>
            <button type="submit" form="roster-assign-form" className="btn-primary" disabled={busy}>
              {busy ? 'Assigning…' : 'Assign shift'}
            </button>
          </>
        }
      >
        <form id="roster-assign-form" className="space-y-4" onSubmit={submitAssign}>
          {assignEmployeeName && (
            <p className="text-meta text-stone-500">
              Rostering <span className="font-semibold text-stone-800">{assignEmployeeName}</span> on{' '}
              <span className="tabular font-semibold text-stone-800">{formatDate(assignDate)}</span>.
            </p>
          )}

          {/* The employee picker is an async surface of its own, so it gets its own DataState. */}
          <DataState
            loading={employeesLoading}
            error={employeesError}
            onRetry={reloadEmployees}
            isEmpty={employees.length === 0}
            emptyTitle="No employees available"
            emptyDescription="No employee matched the current department filter."
            skeleton={<div className="py-4 text-meta text-stone-500">Loading employees…</div>}
          >
            <Select
              label="Employee"
              required
              placeholder="Select employee"
              options={employeeOptions}
              value={assignEmployeeId}
              onChange={(event) => {
                const value = event.target.value
                setAssignEmployeeId(value)
                setAssignEmployeeName(
                  employees.find((employee) => String(employee.id) === value)?.full_name ?? '',
                )
              }}
            />
          </DataState>

          <FormField label="Date" required htmlFor="roster-assign-date">
            <input
              id="roster-assign-date"
              type="date"
              required
              className="input tabular"
              value={assignDate}
              onChange={(event) => setAssignDate(event.target.value)}
            />
          </FormField>

          {/* The shift list is a second async surface — same three states. */}
          <DataState
            loading={shiftsLoading}
            error={shiftsError}
            onRetry={reloadShifts}
            isEmpty={shifts.length === 0}
            emptyTitle="No active shifts"
            emptyDescription="Create a shift pattern before rostering."
            skeleton={<div className="py-4 text-meta text-stone-500">Loading shifts…</div>}
          >
            <Select
              label="Shift"
              required
              placeholder="Select shift"
              options={shiftOptions}
              value={assignShiftId}
              onChange={(event) => setAssignShiftId(event.target.value)}
            />
          </DataState>

          <TextInput
            label="Notes"
            hint="Optional — shown on hover over the roster square."
            value={assignNotes}
            onChange={(event) => setAssignNotes(event.target.value)}
          />

          {assignError && (
            <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-meta text-red-700 ring-1 ring-inset ring-red-200">
              {assignError}
            </p>
          )}
        </form>
      </Modal>

      <p className="mt-2 text-micro text-stone-400">
        <Badge tone="neutral">Conflicts</Badge> A second assignment for the same employee on the same
        date is refused with a 409 and the server&apos;s reason is shown on the form.
      </p>
    </>
  )
}

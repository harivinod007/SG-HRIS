import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { PageHeader, Section } from '@/components/PageHeader'
import { StatCard, BarRow } from '@/components/StatCard'
import { DataState, EmptyState } from '@/components/States'
import { Badge, StatusBadge } from '@/components/Badge'
import { useAuth } from '@/lib/auth'
import { useFetch } from '@/lib/useApi'
import { api, ApiError } from '@/lib/api'
import type { Page } from '@/lib/api'
import { describeExpiry, formatDate, formatDays, formatNumber } from '@/lib/format'

interface DepartmentRow {
  id: number
  name: string
  employee_count: number
}

interface UpcomingItem {
  trigger_type: string
  entity_type: string
  entity_id: number
  employee_id: number
  employee_name: string
  title: string
  due_date: string
  days_remaining: number
  severity: 'INFO' | 'DUE_SOON' | 'OVERDUE'
}

interface LeaveRequestRow {
  id: number
  leave_type_name: string
  start_date: string
  end_date: string
  days_requested: string
  status: string
}

interface ClaimRow {
  id: number
  claim_type_name: string
  claim_date: string
  amount: number
  status: string
}

type StatValue = number | 'forbidden' | undefined

const HR_ROLES: ('ADMIN' | 'HR_MANAGER' | 'HR_EXEC')[] = ['ADMIN', 'HR_MANAGER', 'HR_EXEC']

/**
 * Try a single count-only request (``size=1``), returning the page total.
 *
 * A 403 is expected for roles the underlying endpoint does not serve â€” that tile is
 * rendered as unavailable rather than the page crashing.
 */
async function fetchCount(path: string): Promise<StatValue> {
  try {
    const page = await api.get<Page<unknown>>(path)
    return page.total
  } catch (caught) {
    if (caught instanceof ApiError && caught.status === 403) return 'forbidden'
    return undefined
  }
}

function severityTone(severity: UpcomingItem['severity']): 'danger' | 'warning' | 'info' {
  if (severity === 'OVERDUE') return 'danger'
  if (severity === 'DUE_SOON') return 'warning'
  return 'info'
}

/** A stat tile that degrades to an explanatory placeholder instead of a fabricated number. */
function StatTile({ label, value, to }: { label: string; value: StatValue; to?: string }) {
  if (value === undefined || value === 'forbidden') {
    return (
      <div className="card p-4">
        <p className="label-micro">{label}</p>
        <p className="mt-2 text-meta text-stone-400">
          {value === 'forbidden' ? 'Not visible to your role' : 'Unavailable right now'}
        </p>
      </div>
    )
  }
  return <StatCard label={label} value={formatNumber(value)} to={to} />
}

export default function Dashboard() {
  const { user, hasRole } = useAuth()
  const isHr = hasRole(...HR_ROLES)

  // The dashboard summary endpoint is under concurrent construction and may 404 â€” every
  // stat below has an independent fallback so one missing source never blanks the page.
  const [dashboard, setDashboard] = useState<Record<string, unknown> | null>(null)
  const [dashboardFailed, setDashboardFailed] = useState(false)
  const [dashboardChecked, setDashboardChecked] = useState(false)

  const [headcount, setHeadcount] = useState<StatValue>(undefined)
  const [onProbation, setOnProbation] = useState<StatValue>(undefined)
  const [pendingLeave, setPendingLeave] = useState<StatValue>(undefined)
  const [pendingClaims, setPendingClaims] = useState<StatValue>(undefined)
  const [openVacancies, setOpenVacancies] = useState<StatValue>(undefined)

  useEffect(() => {
    let cancelled = false

    async function loadDashboard() {
      try {
        const data = await api.get<Record<string, unknown>>('/api/reports/dashboard')
        if (!cancelled) setDashboard(data)
      } catch {
        if (!cancelled) setDashboardFailed(true)
      } finally {
        if (!cancelled) setDashboardChecked(true)
      }
    }

    void loadDashboard()
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!dashboardChecked || !dashboardFailed) return
    let cancelled = false

    async function loadFallback() {
      const [headcountResult, probationResult, leaveResult, claimsResult, vacancyResult] =
        await Promise.all([
          fetchCount('/api/employees?size=1'),
          fetchCount('/api/employees?status=PROBATION&size=1'),
          fetchCount('/api/leave/requests?status=PENDING&size=1'),
          fetchCount('/api/claims?status=PENDING&size=1'),
          fetchCount('/api/recruitment/vacancies?status=PUBLISHED&size=1'),
        ])
      if (cancelled) return
      setHeadcount(headcountResult)
      setOnProbation(probationResult)
      setPendingLeave(leaveResult)
      setPendingClaims(claimsResult)
      setOpenVacancies(vacancyResult)
    }

    void loadFallback()
    return () => {
      cancelled = true
    }
  }, [dashboardChecked, dashboardFailed])

  function fromDashboard(...keys: string[]): StatValue {
    if (!dashboard) return undefined
    for (const key of keys) {
      const value = dashboard[key]
      if (typeof value === 'number') return value
    }
    return undefined
  }

  const tiles: { label: string; value: StatValue; to?: string }[] = dashboard
    ? [
        {
          label: 'Headcount',
          value: fromDashboard('headcount', 'total_employees', 'employee_count'),
          to: isHr ? '/employees' : undefined,
        },
        {
          label: 'On probation',
          value: fromDashboard('on_probation', 'probation_count'),
          to: isHr ? '/employees' : undefined,
        },
        {
          label: 'Pending leave',
          value: fromDashboard('pending_leave', 'pending_leave_requests'),
          to: '/leave/requests',
        },
        {
          label: 'Pending claims',
          value: fromDashboard('pending_claims', 'pending_claims_count'),
          to: '/claims',
        },
        {
          label: 'Open vacancies',
          value: fromDashboard('open_vacancies', 'open_vacancy_count'),
          to: isHr ? '/recruitment/vacancies' : undefined,
        },
      ]
    : [
        { label: 'Headcount', value: headcount, to: isHr ? '/employees' : undefined },
        { label: 'On probation', value: onProbation, to: isHr ? '/employees' : undefined },
        { label: 'Pending leave', value: pendingLeave, to: '/leave/requests' },
        { label: 'Pending claims', value: pendingClaims, to: '/claims' },
        {
          label: 'Open vacancies',
          value: openVacancies,
          to: isHr ? '/recruitment/vacancies' : undefined,
        },
      ]

  const { data: departments, loading: departmentsLoading, error: departmentsError, reload: reloadDepartments } =
    useFetch<DepartmentRow[]>('/api/departments')
  const maxDepartmentCount = Math.max(1, ...(departments ?? []).map((d) => d.employee_count))

  const {
    data: upcoming,
    loading: upcomingLoading,
    error: upcomingError,
    reload: reloadUpcoming,
  } = useFetch<UpcomingItem[]>(isHr ? '/api/workflow/upcoming' : null)

  const myLeavePath = user?.employee_id
    ? `/api/leave/requests?employee_id=${user.employee_id}&status=PENDING&size=5`
    : null
  const myClaimsPath = user?.employee_id
    ? `/api/claims?employee_id=${user.employee_id}&status=PENDING&size=5`
    : null

  const {
    data: myLeavePage,
    loading: myLeaveLoading,
    error: myLeaveError,
  } = useFetch<Page<LeaveRequestRow>>(myLeavePath)
  const {
    data: myClaimsPage,
    loading: myClaimsLoading,
    error: myClaimsError,
  } = useFetch<Page<ClaimRow>>(myClaimsPath)

  return (
    <>
      <PageHeader
        title="Dashboard"
        description={`Welcome back${user?.full_name ? `, ${user.full_name}` : ''}.`}
      />

      <Section title="Overview">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          {tiles.map((tile) => (
            <StatTile key={tile.label} label={tile.label} value={tile.value} to={tile.to} />
          ))}
        </div>
      </Section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Section title="Headcount by department">
          <div className="card p-4">
            <DataState
              loading={departmentsLoading}
              error={departmentsError}
              isEmpty={(departments ?? []).length === 0}
              onRetry={reloadDepartments}
              emptyTitle="No departments yet"
            >
              <div className="divide-y divide-stone-100">
                {(departments ?? []).map((department) => (
                  <BarRow
                    key={department.id}
                    label={department.name}
                    value={department.employee_count}
                    max={maxDepartmentCount}
                    display={String(department.employee_count)}
                  />
                ))}
              </div>
            </DataState>
          </div>
        </Section>

        {isHr && (
          <Section title="Expiring soon" description="Probation, contract, work pass and certification alerts">
            <div className="card overflow-hidden">
              <DataState
                loading={upcomingLoading}
                error={upcomingError}
                isEmpty={(upcoming ?? []).length === 0}
                onRetry={reloadUpcoming}
                emptyTitle="Nothing due"
                emptyDescription="No probation, contract, work pass or certification items are approaching."
              >
                <ul className="divide-y divide-stone-100">
                  {(upcoming ?? []).slice(0, 8).map((item, index) => (
                    <li key={`${item.entity_type}-${item.entity_id}-${index}`} className="flex items-start justify-between gap-3 px-4 py-3">
                      <div className="min-w-0">
                        <p className="truncate text-meta font-semibold text-stone-800">{item.title}</p>
                        <p className="mt-0.5 truncate text-meta text-stone-500">{item.employee_name}</p>
                      </div>
                      <div className="shrink-0 text-right">
                        <Badge tone={severityTone(item.severity)}>{describeExpiry(item.days_remaining)}</Badge>
                        <p className="mt-1 text-micro text-stone-400">{formatDate(item.due_date)}</p>
                      </div>
                    </li>
                  ))}
                </ul>
              </DataState>
            </div>
          </Section>
        )}

        <Section title="My pending actions" className={isHr ? '' : 'lg:col-span-2'}>
          {!user?.employee_id ? (
            <div className="card">
              <EmptyState
                title="No linked employee record"
                description="Your account is not linked to an employee record, so there is nothing personal to show here."
              />
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="card overflow-hidden">
                <div className="border-b border-stone-200 bg-stone-50/60 px-4 py-2.5">
                  <p className="text-meta font-semibold text-stone-800">My pending leave</p>
                </div>
                <DataState
                  loading={myLeaveLoading}
                  error={myLeaveError}
                  isEmpty={(myLeavePage?.items ?? []).length === 0}
                  emptyTitle="No pending leave"
                  emptyDescription="You have no leave requests awaiting approval."
                >
                  <ul className="divide-y divide-stone-100">
                    {(myLeavePage?.items ?? []).map((row) => (
                      <li key={row.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                        <div className="min-w-0">
                          <p className="truncate text-meta font-semibold text-stone-800">{row.leave_type_name}</p>
                          <p className="text-micro text-stone-500">
                            {formatDate(row.start_date)} â€“ {formatDate(row.end_date)} Â· {formatDays(row.days_requested)} day(s)
                          </p>
                        </div>
                        <StatusBadge status={row.status} />
                      </li>
                    ))}
                  </ul>
                </DataState>
              </div>

              <div className="card overflow-hidden">
                <div className="border-b border-stone-200 bg-stone-50/60 px-4 py-2.5">
                  <p className="text-meta font-semibold text-stone-800">My pending claims</p>
                </div>
                <DataState
                  loading={myClaimsLoading}
                  error={myClaimsError}
                  isEmpty={(myClaimsPage?.items ?? []).length === 0}
                  emptyTitle="No pending claims"
                  emptyDescription="You have no claims awaiting approval."
                >
                  <ul className="divide-y divide-stone-100">
                    {(myClaimsPage?.items ?? []).map((row) => (
                      <li key={row.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                        <div className="min-w-0">
                          <p className="truncate text-meta font-semibold text-stone-800">{row.claim_type_name}</p>
                          <p className="text-micro text-stone-500">{formatDate(row.claim_date)}</p>
                        </div>
                        <StatusBadge status={row.status} />
                      </li>
                    ))}
                  </ul>
                </DataState>
              </div>
            </div>
          )}
        </Section>
      </div>

      <p className="mt-2 text-micro text-stone-400">
        <Link to="/self-service" className="hover:text-stone-600 hover:underline">
          Go to my self-service hub
        </Link>
      </p>
    </>
  )
}

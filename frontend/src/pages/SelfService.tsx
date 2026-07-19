import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataState, EmptyState, Skeleton } from '@/components/States'
import { Avatar } from '@/components/DataTable'
import { Badge, StatusBadge } from '@/components/Badge'
import { Field } from '@/components/StatCard'
import { useAuth } from '@/lib/auth'
import { useFetch, errorMessage } from '@/lib/useApi'
import { api, ApiError } from '@/lib/api'
import { formatDate, formatDays, formatHours, formatMoney, humaniseRole } from '@/lib/format'

interface EmployeeProfile {
  id: number
  full_name: string
  staff_no: string
  email: string
  phone: string | null
  department_name: string | null
  job_title: string
  status: string
  join_date: string
}

interface LeaveBalanceRow {
  leave_type_id: number
  leave_type_name: string
  entitled_days: string
  taken_days: string
  available_days: string
}

interface ClaimRow {
  id: number
  claim_type_name: string
  claim_date: string
  amount: number
  status: string
}

interface TrainingRow {
  id: number
  course_name: string | null
  completed_on: string
  result: string
}

interface RosterDayCell {
  date: string
  shift_code: string | null
  scheduled_hours: string | null
}

interface RosterWeekRow {
  employee_id: number
  employee_name: string
  days: RosterDayCell[]
}

interface RosterWeek {
  week_start: string
  week_end: string
  rows: RosterWeekRow[]
}

export default function SelfService() {
  const { user } = useAuth()

  const [profile, setProfile] = useState<EmployeeProfile | null>(null)
  const [profileLoading, setProfileLoading] = useState(true)
  const [forbidden, setForbidden] = useState(false)
  const [profileError, setProfileError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setProfileLoading(true)
    setForbidden(false)
    setProfileError(null)
    api
      .get<EmployeeProfile>('/api/employees/me')
      .then((data) => {
        if (!cancelled) setProfile(data)
      })
      .catch((caught: unknown) => {
        if (cancelled) return
        if (caught instanceof ApiError && caught.status === 403) setForbidden(true)
        else setProfileError(errorMessage(caught))
      })
      .finally(() => {
        if (!cancelled) setProfileLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const {
    data: balances,
    loading: balancesLoading,
    error: balancesError,
    reload: reloadBalances,
  } = useFetch<LeaveBalanceRow[]>(profile ? '/api/leave/balances/me' : null)

  const {
    data: claims,
    loading: claimsLoading,
    error: claimsError,
    reload: reloadClaims,
  } = useFetch<ClaimRow[]>(profile ? '/api/claims/me' : null)

  const {
    data: training,
    loading: trainingLoading,
    error: trainingError,
    reload: reloadTraining,
  } = useFetch<TrainingRow[]>(profile ? `/api/training/history/${profile.id}` : null)

  const {
    data: roster,
    loading: rosterLoading,
    error: rosterError,
    reload: reloadRoster,
  } = useFetch<RosterWeek>(profile ? '/api/attendance/roster/me' : null)

  // `/roster/me` returns the same week shape as the manager grid but with exactly one
  // row — the caller's — so an EMPLOYEE never touches the manager-only `/roster`.
  // This section is titled "upcoming", so days that have already passed are dropped.
  // Remaining "Off" days are kept — knowing you are off on Thursday is as useful as
  // knowing Wednesday's shift.
  const today = new Date().toISOString().slice(0, 10)
  const myWeek = roster?.rows[0]?.days ?? []
  const myShifts = myWeek.filter((day) => day.date >= today)

  if (profileLoading) {
    return (
      <>
        <PageHeader title="Self-service" />
        <div className="card flex items-center gap-3 p-4">
          <Skeleton className="h-11 w-11 rounded-full" />
          <div className="min-w-0 flex-1 space-y-2">
            <Skeleton className="h-4 w-40" />
            <Skeleton className="h-3 w-28" />
          </div>
        </div>
        <div className="card mt-3 grid grid-cols-2 gap-x-4 gap-y-3 p-4">
          {Array.from({ length: 6 }).map((_, index) => (
            <Skeleton key={index} className="h-8 w-full" />
          ))}
        </div>
      </>
    )
  }

  if (forbidden) {
    return (
      <>
        <PageHeader title="Self-service" />
        <EmptyState
          title="No employee record linked"
          description="This account is not linked to an employee record, so there is no personal workspace to show. Contact HR if you believe this is a mistake."
        />
      </>
    )
  }

  if (profileError || !profile) {
    return (
      <>
        <PageHeader title="Self-service" />
        <EmptyState title="Unable to load your workspace" description={profileError ?? undefined} />
      </>
    )
  }

  return (
    <>
      <PageHeader title="Self-service" description="Your personal HR workspace." />

      <Section>
        <div className="card flex items-center gap-3 p-4">
          <Avatar name={profile.full_name} className="h-11 w-11 text-body" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-heading text-stone-900">{profile.full_name}</p>
            <p className="truncate text-meta text-stone-500">
              {profile.job_title}
              {profile.department_name ? ` · ${profile.department_name}` : ''}
            </p>
          </div>
          <StatusBadge status={profile.status} />
        </div>

        <div className="card mt-3 grid grid-cols-2 gap-x-4 gap-y-3 p-4">
          <Field label="Staff no.">{profile.staff_no}</Field>
          <Field label="Role">{humaniseRole(user?.role)}</Field>
          <Field label="Email">{profile.email}</Field>
          <Field label="Phone">{profile.phone ?? '—'}</Field>
          <Field label="Joined">{formatDate(profile.join_date)}</Field>
        </div>
      </Section>

      <div className="grid grid-cols-1 gap-3">
        <Link to="/leave/requests" className="card flex min-h-[40px] items-center justify-between p-3.5">
          <span className="text-meta font-semibold text-stone-800">Leave requests</span>
          <span aria-hidden="true" className="text-stone-400">→</span>
        </Link>
        <Link to="/claims" className="card flex min-h-[40px] items-center justify-between p-3.5">
          <span className="text-meta font-semibold text-stone-800">Claims</span>
          <span aria-hidden="true" className="text-stone-400">→</span>
        </Link>
        <Link to="/my-payslips" className="card flex min-h-[40px] items-center justify-between p-3.5">
          <span className="text-meta font-semibold text-stone-800">My payslips</span>
          <span aria-hidden="true" className="text-stone-400">→</span>
        </Link>
      </div>

      <Section title="Leave balances">
        <div className="card overflow-hidden">
          <DataState
            loading={balancesLoading}
            error={balancesError}
            isEmpty={(balances ?? []).length === 0}
            onRetry={reloadBalances}
            emptyTitle="No leave balances yet"
          >
            <ul className="divide-y divide-stone-100">
              {(balances ?? []).map((row) => (
                <li key={row.leave_type_id} className="flex items-center justify-between gap-3 px-4 py-3">
                  <span className="min-w-0 truncate text-meta font-medium text-stone-800">{row.leave_type_name}</span>
                  <span className="tabular shrink-0 text-meta text-stone-600">
                    {formatDays(row.available_days)} / {formatDays(row.entitled_days)} days left
                  </span>
                </li>
              ))}
            </ul>
          </DataState>
        </div>
      </Section>

      <Section title="My claims">
        <div className="card overflow-hidden">
          <DataState
            loading={claimsLoading}
            error={claimsError}
            isEmpty={(claims ?? []).length === 0}
            onRetry={reloadClaims}
            emptyTitle="No claims yet"
            emptyDescription="Claims you submit will appear here."
          >
            <ul className="divide-y divide-stone-100">
              {(claims ?? []).slice(0, 8).map((claim) => (
                <li key={claim.id} className="flex items-center justify-between gap-3 px-4 py-3">
                  <div className="min-w-0">
                    <p className="truncate text-meta font-medium text-stone-800">{claim.claim_type_name}</p>
                    <p className="text-micro text-stone-500">{formatDate(claim.claim_date)}</p>
                  </div>
                  <div className="flex shrink-0 flex-col items-end gap-1">
                    <span className="tabular text-meta font-semibold text-stone-800">{formatMoney(claim.amount)}</span>
                    <StatusBadge status={claim.status} />
                  </div>
                </li>
              ))}
            </ul>
          </DataState>
        </div>
      </Section>

      <Section title="My training">
        <div className="card overflow-hidden">
          <DataState
            loading={trainingLoading}
            error={trainingError}
            isEmpty={(training ?? []).length === 0}
            onRetry={reloadTraining}
            emptyTitle="No completed training yet"
          >
            <ul className="divide-y divide-stone-100">
              {(training ?? []).slice(0, 8).map((record) => (
                <li key={record.id} className="flex items-center justify-between gap-3 px-4 py-3">
                  <span className="min-w-0 truncate text-meta font-medium text-stone-800">
                    {record.course_name ?? 'Training course'}
                  </span>
                  <div className="flex shrink-0 items-center gap-2">
                    <span className="text-micro text-stone-400">{formatDate(record.completed_on)}</span>
                    <Badge tone={record.result === 'PASS' ? 'success' : record.result === 'FAIL' ? 'danger' : 'neutral'}>
                      {record.result}
                    </Badge>
                  </div>
                </li>
              ))}
            </ul>
          </DataState>
        </div>
      </Section>

      <Section title="Upcoming shifts" description="This week's roster">
        <div className="card overflow-hidden">
          <DataState
            loading={rosterLoading}
            error={rosterError}
            isEmpty={myShifts.length === 0}
            onRetry={reloadRoster}
            emptyTitle="Nothing left on this week's roster"
            emptyDescription="You have no remaining rostered days this week."
          >
            <ul className="divide-y divide-stone-100">
              {myShifts.map((day) => (
                <li key={day.date} className="flex items-center justify-between gap-3 px-4 py-3">
                  <span className="text-meta font-medium text-stone-800">{formatDate(day.date)}</span>
                  <span className="text-meta text-stone-500">
                    {day.shift_code
                      ? `${day.shift_code}${day.scheduled_hours ? ` · ${formatHours(day.scheduled_hours)}` : ''}`
                      : 'Off'}
                  </span>
                </li>
              ))}
            </ul>
          </DataState>
        </div>
      </Section>
    </>
  )
}

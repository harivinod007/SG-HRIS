import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { PageHeader, Section } from '@/components/PageHeader'
import { Badge } from '@/components/Badge'
import type { Tone } from '@/components/Badge'
import { StatCard } from '@/components/StatCard'
import { DataState, EmptyState, LoadingBlock } from '@/components/States'
import { TextInput } from '@/components/FormField'
import { useToast } from '@/components/Toast'
import { useAuth, HR_ROLES } from '@/lib/auth'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { api } from '@/lib/api'
import type { Page } from '@/lib/api'
import { formatDate, formatDateTime, formatNumber, humanise } from '@/lib/format'

/**
 * A finalised review as returned by `GET /api/performance/history/{employee_id}`.
 * The endpoint returns a plain array (not a `Page`), most recently finalised first.
 */
interface ReviewHistoryEntry {
  review_id: number
  performance_cycle_id: number
  cycle_name: string
  cycle_type: string
  year: number
  final_rating: number | null
  final_rating_label: string | null
  finalised_at: string | null
}

/** Only the employee fields the picker actually renders. */
interface EmployeeOption {
  id: number
  staff_no: string
  full_name: string
  department_name: string | null
  job_title: string | null
}

/** The 1..5 scale is fixed by the appraisal form; labels mirror the backend enum. */
const RATING_LABELS: Record<number, string> = {
  1: 'Below Expectations',
  2: 'Partially Meets Expectations',
  3: 'Meets Expectations',
  4: 'Exceeds Expectations',
  5: 'Outstanding',
}

const MAX_RATING = 5

/** Consistent traffic-light banding so a rating reads the same everywhere on the page. */
function ratingTone(rating: number | null): Tone {
  if (rating === null) return 'neutral'
  if (rating <= 1) return 'danger'
  if (rating === 2) return 'warning'
  if (rating === 3) return 'neutral'
  if (rating === 4) return 'info'
  return 'success'
}

/** Bar fill per tone — kept local because the trend is a styled div, not a chart library. */
const BAR_FILL: Record<Tone, string> = {
  neutral: 'bg-stone-400',
  success: 'bg-emerald-500',
  warning: 'bg-amber-500',
  danger: 'bg-red-500',
  info: 'bg-sky-500',
  brand: 'bg-brand-500',
}

function ratingLabel(entry: ReviewHistoryEntry): string {
  if (entry.final_rating === null) return 'Not rated'
  return entry.final_rating_label ?? RATING_LABELS[entry.final_rating] ?? 'Rated'
}

export default function PerformanceHistory() {
  const { user, hasRole } = useAuth()
  const toast = useToast()
  const [run, busy] = useAction()

  // The route carries no employee id, so the page defaults to the signed-in user's own
  // history. HR and managers can additionally look up someone else — a UX affordance only;
  // the endpoint's 403 is the real boundary and surfaces through the error state below.
  const canPickEmployee = hasRole('MANAGER', ...HR_ROLES)

  const [employeeId, setEmployeeId] = useState<number | null>(user?.employee_id ?? null)
  const [employeeName, setEmployeeName] = useState<string | null>(
    user?.employee_id ? (user.full_name ?? null) : null,
  )
  const [query, setQuery] = useState('')

  const trimmedQuery = query.trim()
  const searchPath =
    canPickEmployee && trimmedQuery.length >= 2
      ? `/api/employees?search=${encodeURIComponent(trimmedQuery)}&size=20`
      : null
  const {
    data: searchPage,
    loading: searchLoading,
    error: searchError,
    reload: reloadSearch,
  } = useFetch<Page<EmployeeOption>>(searchPath, [trimmedQuery])
  const searchResults = useMemo(() => searchPage?.items ?? [], [searchPage])

  const historyPath = employeeId === null ? null : `/api/performance/history/${employeeId}`
  const {
    data: historyData,
    loading: historyLoading,
    error: historyError,
    reload: reloadHistory,
    setData: setHistoryData,
  } = useFetch<ReviewHistoryEntry[]>(historyPath, [employeeId])

  const history = useMemo(() => historyData ?? [], [historyData])

  // The API returns newest-first. Reverse a COPY so the trend reads left-to-right in
  // chronological order without mutating the fetched array.
  const chronological = useMemo(() => [...history].reverse(), [history])

  const rated = useMemo(
    () => history.filter((entry): entry is ReviewHistoryEntry & { final_rating: number } =>
      entry.final_rating !== null,
    ),
    [history],
  )

  const latestRated = rated[0] ?? null
  const averageRating =
    rated.length > 0
      ? rated.reduce((total, entry) => total + entry.final_rating, 0) / rated.length
      : null

  function selectEmployee(employee: EmployeeOption) {
    setEmployeeId(employee.id)
    setEmployeeName(employee.full_name)
    setQuery('')
  }

  function viewMyOwn() {
    if (!user?.employee_id) return
    setEmployeeId(user.employee_id)
    setEmployeeName(user.full_name ?? null)
    setQuery('')
  }

  /**
   * Explicit refresh. Goes through `useAction` so a failure (most often a 403 when the
   * viewer loses access to the selected employee) is surfaced as a toast rather than
   * silently leaving stale rows on screen.
   */
  async function refresh() {
    if (historyPath === null) return
    try {
      const fresh = await run(() => api.get<ReviewHistoryEntry[]>(historyPath))
      setHistoryData(fresh)
      toast.success('Performance history refreshed')
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  // Neither a linked employee record nor the right to look one up: there is genuinely
  // nothing to render, so say so plainly rather than showing an empty chart.
  if (employeeId === null && !canPickEmployee) {
    return (
      <>
        <PageHeader
          title="Performance history"
          description="Your finalised reviews and rating trend across performance cycles."
        />
        <div className="card">
          <EmptyState
            title="No linked employee record"
            description="Your account is not linked to an employee record, so there is no performance history to show. Ask HR to link your account."
          />
        </div>
      </>
    )
  }

  return (
    <>
      <PageHeader
        title="Performance history"
        description={
          employeeName
            ? `Finalised reviews and rating trend for ${employeeName}.`
            : 'Finalised reviews and rating trend across performance cycles.'
        }
        breadcrumbs={[{ label: 'Performance', to: '/performance/cycles' }, { label: 'History' }]}
        actions={
          <button
            type="button"
            className="btn-secondary"
            onClick={refresh}
            disabled={busy || employeeId === null}
          >
            {busy ? 'Refreshing…' : 'Refresh'}
          </button>
        }
      />

      {canPickEmployee && (
        <Section
          title="Employee"
          description="Search by name or staff number to review someone else's history."
          actions={
            user?.employee_id && employeeId !== user.employee_id ? (
              <button type="button" className="btn-ghost" onClick={viewMyOwn}>
                View my own
              </button>
            ) : undefined
          }
        >
          <div className="card p-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
              <div className="min-w-0 flex-1">
                <TextInput
                  label="Find employee"
                  placeholder="Name or staff number…"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                />
              </div>
              <p className="pb-2 text-meta text-stone-500">
                Viewing:{' '}
                <span className="font-semibold text-stone-800">
                  {employeeName ?? 'no employee selected'}
                </span>
              </p>
            </div>

            {trimmedQuery.length >= 2 && (
              <div className="mt-3 max-h-56 overflow-y-auto rounded-lg border border-stone-200">
                <DataState
                  loading={searchLoading}
                  error={searchError}
                  onRetry={reloadSearch}
                  isEmpty={searchResults.length === 0}
                  emptyTitle="No matching employees"
                  emptyDescription={`Nothing matches “${trimmedQuery}”. Try a different name or staff number.`}
                  skeleton={<LoadingBlock label="Searching" />}
                >
                  <ul className="divide-y divide-stone-100">
                    {searchResults.map((employee) => (
                      <li key={employee.id}>
                        <button
                          type="button"
                          onClick={() => selectEmployee(employee)}
                          className="flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left transition-colors hover:bg-stone-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                        >
                          <span className="min-w-0">
                            <span className="block truncate text-meta font-semibold text-stone-800">
                              {employee.full_name}
                            </span>
                            <span className="block truncate text-micro text-stone-500">
                              {employee.job_title ?? 'No job title'}
                              {employee.department_name ? ` · ${employee.department_name}` : ''}
                            </span>
                          </span>
                          <span className="tabular shrink-0 text-micro text-stone-400">
                            {employee.staff_no}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </DataState>
              </div>
            )}
          </div>
        </Section>
      )}

      {employeeId === null ? (
        <div className="card">
          <EmptyState
            title="No employee selected"
            description="Search for an employee above to open their performance history."
          />
        </div>
      ) : (
        <DataState
          loading={historyLoading}
          error={historyError}
          onRetry={reloadHistory}
          isEmpty={history.length === 0}
          emptyTitle="No finalised reviews yet"
          emptyDescription="This employee has no finalised review in any cycle."
        >
          <Section title="Summary">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <StatCard
                label="Reviews finalised"
                value={formatNumber(history.length)}
                hint={`Across ${formatNumber(new Set(history.map((entry) => entry.year)).size)} year(s)`}
              />
              <StatCard
                label="Latest rating"
                value={latestRated ? ratingLabel(latestRated) : '—'}
                tone={ratingTone(latestRated?.final_rating ?? null)}
                hint={
                  latestRated?.finalised_at
                    ? `Finalised ${formatDateTime(latestRated.finalised_at)}`
                    : 'No rated review yet'
                }
              />
              <StatCard
                label="Average rating"
                value={averageRating === null ? '—' : averageRating.toFixed(1)}
                tone={ratingTone(averageRating === null ? null : Math.round(averageRating))}
                hint={`Over ${formatNumber(rated.length)} rated review(s)`}
              />
            </div>
          </Section>

          <Section
            title="Rating trend"
            description="Oldest to newest, on the fixed 1–5 appraisal scale."
          >
            <div className="card p-4">
              {/* Horizontal scroll keeps a long history from overflowing at 375px. */}
              <div className="overflow-x-auto">
                <ul
                  className="flex min-w-full items-end gap-3 pb-1"
                  aria-label="Final rating by performance cycle, oldest first"
                >
                  {chronological.map((entry) => {
                    const tone = ratingTone(entry.final_rating)
                    const heightPct =
                      entry.final_rating === null ? 0 : (entry.final_rating / MAX_RATING) * 100
                    return (
                      <li
                        key={entry.review_id}
                        className="flex w-24 shrink-0 flex-col items-center gap-1.5 sm:w-28"
                      >
                        <span
                          className={`text-micro font-semibold ${
                            entry.final_rating === null ? 'text-stone-400' : 'text-stone-800'
                          }`}
                        >
                          {entry.final_rating === null ? 'Not rated' : entry.final_rating.toFixed(1)}
                        </span>
                        <div
                          className="flex h-32 w-full items-end rounded-md bg-stone-50"
                          role="img"
                          aria-label={`${entry.cycle_name} ${entry.year}: ${ratingLabel(entry)}`}
                          title={`${entry.cycle_name} (${entry.year}) — ${ratingLabel(entry)}`}
                        >
                          {entry.final_rating === null ? (
                            // A missing rating is a visible gap, never a zero-height ghost.
                            <div className="flex h-full w-full items-center justify-center rounded-md border border-dashed border-stone-300">
                              <span className="text-micro text-stone-400">—</span>
                            </div>
                          ) : (
                            <div
                              className={`w-full rounded-md ${BAR_FILL[tone]}`}
                              style={{ height: `${Math.max(heightPct, 8)}%` }}
                            />
                          )}
                        </div>
                        <span className="tabular text-micro font-semibold text-stone-700">
                          {entry.year}
                        </span>
                        <span
                          className="w-full truncate text-center text-micro text-stone-500"
                          title={entry.cycle_name}
                        >
                          {entry.cycle_name}
                        </span>
                      </li>
                    )
                  })}
                </ul>
              </div>
              <p className="mt-3 border-t border-stone-100 pt-2.5 text-micro text-stone-400">
                Scale: 1 {RATING_LABELS[1]} · 3 {RATING_LABELS[3]} · 5 {RATING_LABELS[5]}
              </p>
            </div>
          </Section>

          <Section
            title="Finalised reviews"
            description="Most recently finalised first. Open a review for the full appraisal."
          >
            <div className="card p-4 sm:p-5">
              <ol className="relative ml-1 border-l border-stone-200">
                {history.map((entry) => {
                  const tone = ratingTone(entry.final_rating)
                  return (
                    <li key={entry.review_id} className="relative pb-5 pl-5 last:pb-0">
                      <span
                        aria-hidden="true"
                        className={`absolute -left-[5px] top-1.5 h-2.5 w-2.5 rounded-full ring-2 ring-white ${
                          entry.final_rating === null ? 'bg-stone-300' : BAR_FILL[tone]
                        }`}
                      />
                      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
                        <div className="min-w-0">
                          <Link
                            to={`/performance/reviews/${entry.review_id}`}
                            className="text-heading text-stone-900 hover:text-brand-600 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                          >
                            {entry.cycle_name}
                          </Link>
                          <p className="mt-0.5 text-meta text-stone-500">
                            {humanise(entry.cycle_type)}
                            <span className="text-stone-300"> · </span>
                            <span className="tabular">{entry.year}</span>
                            <span className="text-stone-300"> · </span>
                            {entry.finalised_at
                              ? `Finalised ${formatDate(entry.finalised_at)}`
                              : 'Finalisation date not recorded'}
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          {entry.final_rating === null ? (
                            <Badge tone="neutral">Not rated</Badge>
                          ) : (
                            <Badge tone={tone}>
                              {entry.final_rating} · {ratingLabel(entry)}
                            </Badge>
                          )}
                        </div>
                      </div>
                    </li>
                  )
                })}
              </ol>
            </div>
          </Section>
        </DataState>
      )}
    </>
  )
}

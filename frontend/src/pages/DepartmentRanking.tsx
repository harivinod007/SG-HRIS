import { useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataTable, Avatar } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { BarRow } from '@/components/StatCard'
import { Badge } from '@/components/Badge'
import type { Tone } from '@/components/Badge'
import { DataState, EmptyState, TableSkeleton } from '@/components/States'
import { Modal } from '@/components/Modal'
import { Select, TextArea } from '@/components/FormField'
import { useToast } from '@/components/Toast'
import { useAuth, HR_ROLES } from '@/lib/auth'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { api } from '@/lib/api'
import type { Page } from '@/lib/api'
import { formatDate, formatNumber, humanise } from '@/lib/format'

interface Department {
  id: number
  name: string
  code: string
  description: string | null
  head_employee_id: number | null
  employee_count: number
}

interface PerformanceCycle {
  id: number
  name: string
  cycle_type: string
  year: number
  opens_on: string
  closes_on: string
  is_open: boolean
}

interface RankingEntry {
  rank_position: number
  employee_id: number
  employee_name: string
  final_rating: number | null
  final_rating_label: string | null
}

interface RankingResponse {
  department_id: number
  cycle_id: number
  rankings: RankingEntry[]
  /** Rating -> count. JSON object keys arrive as strings; read defensively. */
  distribution: Record<string, number>
}

interface ReviewRow {
  id: number
  employee_id: number
  employee_name: string
  performance_cycle_id: number
  state: string
  final_rating: number | null
  calibration_notes: string | null
}

/** The five-point scale used across the performance module. */
const RATING_LABELS: Record<number, string> = {
  1: 'Below Expectations',
  2: 'Partially Meets Expectations',
  3: 'Meets Expectations',
  4: 'Exceeds Expectations',
  5: 'Outstanding',
}

/** Highest rating first, so the distribution reads top-down like a leaderboard. */
const RATING_SCALE = [5, 4, 3, 2, 1]

/** Never a wall of crimson — only a genuine "below expectations" bar reads as danger. */
const RATING_TONE: Record<number, Tone> = {
  1: 'danger',
  2: 'warning',
  3: 'neutral',
  4: 'info',
  5: 'success',
}

/**
 * Read one rating's count out of the distribution map.
 *
 * The backend serialises the keys as JSON object keys (strings), but a client-side
 * transform could just as easily hand us numbers — look up both rather than trusting one.
 */
function distributionCount(distribution: Record<string, number> | undefined, rating: number): number {
  if (!distribution) return 0
  const raw = distribution[String(rating)] ?? distribution[rating as unknown as string]
  return typeof raw === 'number' && Number.isFinite(raw) ? raw : 0
}

export default function DepartmentRanking() {
  const { user, hasRole } = useAuth()
  const toast = useToast()
  const [run, busy] = useAction()

  // Role gating here is UX only — the ranking and review endpoints enforce it server-side,
  // and a MANAGER asking for someone else's department still gets a 403 we surface below.
  const canCalibrate = hasRole(...HR_ROLES)

  const {
    data: departmentData,
    loading: departmentsLoading,
    error: departmentsError,
    reload: reloadDepartments,
  } = useFetch<Department[]>('/api/departments')
  const {
    data: cycleData,
    loading: cyclesLoading,
    error: cyclesError,
    reload: reloadCycles,
  } = useFetch<Page<PerformanceCycle>>('/api/performance/cycles?size=200')

  const departments = useMemo(() => departmentData ?? [], [departmentData])
  const cycles = useMemo(() => cycleData?.items ?? [], [cycleData])

  const [departmentId, setDepartmentId] = useState('')
  const [cycleId, setCycleId] = useState('')

  // Default a manager straight to their own department (the only one they may read) and
  // everyone else to the first, so the page shows something real without a manual pick.
  useEffect(() => {
    if (departmentId || departments.length === 0) return
    const own = user?.department_name
      ? departments.find((department) => department.name === user.department_name)
      : undefined
    setDepartmentId(String(own?.id ?? departments[0].id))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [departments])

  // Prefer the currently open cycle; fall back to the most recent one on the list.
  useEffect(() => {
    if (cycleId || cycles.length === 0) return
    const open = cycles.find((cycle) => cycle.is_open)
    setCycleId(String(open?.id ?? cycles[cycles.length - 1].id))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cycles])

  const rankingsPath =
    departmentId && cycleId
      ? `/api/performance/rankings?department_id=${departmentId}&cycle_id=${cycleId}`
      : null
  const {
    data: rankingData,
    loading: rankingsLoading,
    error: rankingsError,
    reload: reloadRankings,
  } = useFetch<RankingResponse>(rankingsPath, [departmentId, cycleId])

  const rankings = useMemo(() => rankingData?.rankings ?? [], [rankingData])
  const selectedDepartment = departments.find((department) => String(department.id) === departmentId)
  const selectedCycle = cycles.find((cycle) => String(cycle.id) === cycleId)

  const counts = RATING_SCALE.map((rating) => distributionCount(rankingData?.distribution, rating))
  // Guard the Math.max — spreading an empty array yields -Infinity and a NaN bar width.
  const maxCount = counts.length > 0 ? Math.max(0, ...counts) : 0
  const ratedTotal = counts.reduce((sum, count) => sum + count, 0)

  // ---- Calibration -------------------------------------------------------------------

  const [target, setTarget] = useState<RankingEntry | null>(null)
  const [reviewId, setReviewId] = useState<number | null>(null)
  const [resolving, setResolving] = useState(false)
  const [resolveError, setResolveError] = useState<string | null>(null)
  const [ratingDraft, setRatingDraft] = useState('')
  const [notesDraft, setNotesDraft] = useState('')
  const [formError, setFormError] = useState<string | null>(null)

  // The ranking payload carries no review id, so resolve it when the dialog opens. A
  // department can rank an employee whose review row is not reachable by this user — that
  // is a real state, not a crash, so it becomes an inline explanation.
  useEffect(() => {
    if (!target || !cycleId) return
    let cancelled = false

    setResolving(true)
    setResolveError(null)
    setReviewId(null)

    api
      .get<Page<ReviewRow>>('/api/performance/reviews', {
        employee_id: target.employee_id,
        performance_cycle_id: Number(cycleId),
        size: 1,
      })
      .then((page) => {
        if (cancelled) return
        const review = page.items[0]
        if (!review) {
          setResolveError(
            `No review record exists for ${target.employee_name} in this cycle, so there is nothing to calibrate.`,
          )
          return
        }
        setReviewId(review.id)
        setRatingDraft(String(review.final_rating ?? target.final_rating ?? ''))
        setNotesDraft(review.calibration_notes ?? '')
      })
      .catch((caught: unknown) => {
        if (!cancelled) setResolveError(errorMessage(caught))
      })
      .finally(() => {
        if (!cancelled) setResolving(false)
      })

    return () => {
      cancelled = true
    }
  }, [target, cycleId])

  function openCalibration(row: RankingEntry) {
    if (!canCalibrate) return
    setFormError(null)
    setRatingDraft(String(row.final_rating ?? ''))
    setNotesDraft('')
    setTarget(row)
  }

  function closeCalibration() {
    setTarget(null)
    setReviewId(null)
    setResolveError(null)
    setFormError(null)
  }

  async function submitCalibration(event: FormEvent) {
    event.preventDefault()
    if (!reviewId || !target) return
    setFormError(null)

    try {
      await run(() =>
        api.patch(`/api/performance/reviews/${reviewId}`, {
          final_rating: Number(ratingDraft),
          calibration_notes: notesDraft.trim() ? notesDraft.trim() : undefined,
        }),
      )
      toast.success(`${target.employee_name} calibrated to ${ratingDraft}`)
      closeCalibration()
      reloadRankings()
    } catch (caught) {
      // A 403 (wrong department), 409 (review not finalised) or 422 all carry a server
      // `detail` — show it in place and as a toast rather than failing silently.
      const message = errorMessage(caught)
      setFormError(message)
      toast.error(message)
    }
  }

  // ---- Table -------------------------------------------------------------------------

  const columns: Column<RankingEntry>[] = [
    {
      key: 'rank',
      header: 'Rank',
      align: 'right',
      className: 'tabular',
      sortValue: (row) => row.rank_position,
      render: (row) => <span className="font-semibold text-stone-800">#{row.rank_position}</span>,
    },
    {
      key: 'employee',
      header: 'Employee',
      sortValue: (row) => row.employee_name,
      render: (row) => (
        <div className="flex items-center gap-2.5">
          <Avatar name={row.employee_name} />
          <span className="min-w-0 truncate font-medium text-stone-800">{row.employee_name}</span>
        </div>
      ),
    },
    {
      key: 'rating',
      header: 'Final rating',
      align: 'right',
      className: 'tabular',
      sortValue: (row) => row.final_rating,
      render: (row) =>
        row.final_rating === null ? (
          <span className="text-stone-400">—</span>
        ) : (
          <span className="font-semibold text-stone-800">{row.final_rating}</span>
        ),
    },
    {
      key: 'label',
      header: 'Band',
      hideOnMobile: true,
      sortValue: (row) => row.final_rating,
      render: (row) => {
        const label = row.final_rating_label ?? (row.final_rating ? RATING_LABELS[row.final_rating] : null)
        if (!label) return <span className="text-stone-400">—</span>
        return <Badge tone={row.final_rating ? RATING_TONE[row.final_rating] : 'neutral'}>{label}</Badge>
      },
    },
  ]

  if (canCalibrate) {
    columns.push({
      key: 'actions',
      header: <span className="sr-only">Actions</span>,
      align: 'right',
      render: (row) => (
        <button
          type="button"
          className="btn-secondary px-2.5 py-1"
          onClick={(event) => {
            event.stopPropagation()
            openCalibration(row)
          }}
          aria-label={`Adjust the final rating for ${row.employee_name}`}
        >
          Adjust
        </button>
      ),
    })
  }

  const contextLabel = selectedDepartment && selectedCycle
    ? `${selectedDepartment.name} · ${selectedCycle.name}`
    : 'this department and cycle'

  return (
    <>
      <PageHeader
        title="Department ranking"
        description="Finalised review ratings ranked within one department for one performance cycle."
        breadcrumbs={[{ label: 'Performance', to: '/performance/cycles' }, { label: 'Ranking' }]}
      />

      <Section
        title="Scope"
        description="Rankings are calculated per department, per cycle, from finalised reviews only."
      >
        <div className="card p-4">
          <DataState
            loading={departmentsLoading || cyclesLoading}
            error={departmentsError ?? cyclesError}
            onRetry={() => {
              reloadDepartments()
              reloadCycles()
            }}
            isEmpty={departments.length === 0 || cycles.length === 0}
            emptyTitle="Nothing to rank yet"
            emptyDescription="Rankings need at least one department and one performance cycle to exist."
          >
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Select
                label="Department"
                placeholder="Select a department"
                value={departmentId}
                onChange={(event) => setDepartmentId(event.target.value)}
                options={departments.map((department) => ({
                  value: department.id,
                  label: `${department.name} (${formatNumber(department.employee_count)})`,
                }))}
              />
              <Select
                label="Performance cycle"
                placeholder="Select a cycle"
                value={cycleId}
                onChange={(event) => setCycleId(event.target.value)}
                options={cycles.map((cycle) => ({
                  value: cycle.id,
                  label: `${cycle.name} · ${humanise(cycle.cycle_type)} ${cycle.year}`,
                }))}
              />
            </div>

            {selectedCycle && (
              <p className="mt-3 flex flex-wrap items-center gap-2 text-meta text-stone-500">
                <Badge tone={selectedCycle.is_open ? 'success' : 'neutral'}>
                  {selectedCycle.is_open ? 'Open' : 'Closed'}
                </Badge>
                <span className="tabular">
                  {formatDate(selectedCycle.opens_on)} &rarr; {formatDate(selectedCycle.closes_on)}
                </span>
              </p>
            )}
          </DataState>
        </div>
      </Section>

      {!departmentId || !cycleId ? (
        <div className="card">
          <EmptyState
            title="Choose a department and a cycle"
            description="Pick both above to see how that department's finalised ratings rank."
          />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
          <Section
            title="Ranked employees"
            description={
              ratedTotal > 0 ? `${formatNumber(ratedTotal)} rated review(s)` : undefined
            }
            className="lg:col-span-3"
          >
            {/*
              A department where nobody has a finalised, rated review is a normal, expected
              state — the backend returns an empty list rather than an error, and this
              renders an explanation rather than a blank table or a crash.
            */}
            <DataState
              loading={rankingsLoading}
              error={rankingsError}
              onRetry={reloadRankings}
              isEmpty={rankings.length === 0}
              emptyTitle="No rated reviews for this department"
              emptyDescription={`No employee in ${
                selectedDepartment?.name ?? 'this department'
              } has a finalised, rated review for ${selectedCycle?.name ?? 'this cycle'} yet.`}
              skeleton={
                <div className="card overflow-hidden">
                  <TableSkeleton rows={6} columns={4} />
                </div>
              }
            >
              <DataTable
                rows={rankings}
                columns={columns}
                rowKey={(row) => row.employee_id}
                onRowClick={canCalibrate ? openCalibration : undefined}
                searchable
                searchPlaceholder="Search employees…"
                searchFields={(row) => row.employee_name}
                emptyTitle="No rated reviews for this department"
              />
            </DataState>
          </Section>

          <Section title="Rating distribution" className="lg:col-span-2">
            <div className="card p-4">
              <DataState
                loading={rankingsLoading}
                error={rankingsError}
                onRetry={reloadRankings}
                isEmpty={ratedTotal === 0}
                emptyTitle="No distribution yet"
                emptyDescription={`Ratings appear here once reviews are finalised for ${contextLabel}.`}
              >
                <div className="divide-y divide-stone-100">
                  {RATING_SCALE.map((rating) => {
                    const count = distributionCount(rankingData?.distribution, rating)
                    return (
                      <BarRow
                        key={rating}
                        label={`${rating} — ${RATING_LABELS[rating]}`}
                        value={count}
                        max={maxCount}
                        display={formatNumber(count)}
                        tone={RATING_TONE[rating]}
                      />
                    )
                  })}
                </div>
                <p className="mt-3 border-t border-stone-100 pt-3 text-micro text-stone-400">
                  Counts cover finalised reviews only, so they can trail the department's
                  headcount while a cycle is still in progress.
                </p>
              </DataState>
            </div>
          </Section>
        </div>
      )}

      <Modal
        open={target !== null}
        onClose={closeCalibration}
        title="Adjust final rating"
        description={
          target ? `Calibrating ${target.employee_name} for ${selectedCycle?.name ?? 'this cycle'}.` : undefined
        }
        size="md"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={closeCalibration} disabled={busy}>
              Cancel
            </button>
            <button
              type="submit"
              form="calibration-form"
              className="btn-primary"
              disabled={busy || resolving || reviewId === null || !ratingDraft}
            >
              {busy ? 'Saving…' : 'Save calibration'}
            </button>
          </>
        }
      >
        {resolving ? (
          <p className="text-meta text-stone-500">Locating the review record…</p>
        ) : resolveError ? (
          <p className="rounded-lg bg-amber-50 px-3 py-2 text-meta text-amber-800" role="alert">
            {resolveError}
          </p>
        ) : (
          <form id="calibration-form" className="flex flex-col gap-4" onSubmit={submitCalibration}>
            {formError && (
              <p className="rounded-lg bg-red-50 px-3 py-2 text-meta text-red-700" role="alert">
                {formError}
              </p>
            )}
            <Select
              label="Final rating"
              required
              value={ratingDraft}
              onChange={(event) => setRatingDraft(event.target.value)}
              placeholder="Select a rating"
              options={RATING_SCALE.map((rating) => ({
                value: rating,
                label: `${rating} — ${RATING_LABELS[rating]}`,
              }))}
              hint="Calibration moves the employee's position in the department ranking."
            />
            <TextArea
              label="Calibration notes"
              value={notesDraft}
              onChange={(event) => setNotesDraft(event.target.value)}
              hint="Why the rating was moved. Visible to HR on the review record."
            />
          </form>
        )}
      </Modal>
    </>
  )
}

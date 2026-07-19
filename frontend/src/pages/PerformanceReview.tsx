import { useEffect, useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'

import { PageHeader, Section } from '@/components/PageHeader'
import { Badge } from '@/components/Badge'
import { Field } from '@/components/StatCard'
import { DataState, EmptyState } from '@/components/States'
import { TextArea } from '@/components/FormField'
import { Stepper } from '@/components/Tabs'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { HR_ROLES, useAuth } from '@/lib/auth'
import { formatDate, formatDateTime } from '@/lib/format'

type ReviewState = 'DRAFT' | 'SELF_ASSESSED' | 'MANAGER_REVIEWED' | 'CALIBRATED' | 'FINALISED'

/** Ordered states — the index doubles as the Stepper's `currentIndex`. */
const STATE_ORDER: ReviewState[] = [
  'DRAFT',
  'SELF_ASSESSED',
  'MANAGER_REVIEWED',
  'CALIBRATED',
  'FINALISED',
]

const STEP_LABELS = ['Draft', 'Self', 'Manager', 'Calibrated', 'Finalised']

/**
 * The authoritative transition table, mirrored from
 * ``backend/app/models/performance.py::ALLOWED_REVIEW_TRANSITIONS``.
 *
 * Each state has at most one legal successor, so the UI only ever offers a single action.
 * Anything not in this table is never rendered — not even as a disabled control.
 */
const NEXT_STATE: Record<ReviewState, ReviewState | null> = {
  DRAFT: 'SELF_ASSESSED',
  SELF_ASSESSED: 'MANAGER_REVIEWED',
  MANAGER_REVIEWED: 'CALIBRATED',
  CALIBRATED: 'FINALISED',
  FINALISED: null,
}

const TRANSITION_LABEL: Record<ReviewState, string> = {
  DRAFT: 'Submit self-assessment',
  SELF_ASSESSED: 'Submit manager review',
  MANAGER_REVIEWED: 'Calibrate',
  CALIBRATED: 'Finalise',
  FINALISED: '',
}

/** Who the org is waiting on, shown to everyone who is *not* the authorised actor. */
const WAITING_ON: Record<ReviewState, string> = {
  DRAFT: 'Awaiting the employee’s self-assessment.',
  SELF_ASSESSED: 'Awaiting the manager’s review.',
  MANAGER_REVIEWED: 'Awaiting HR calibration.',
  CALIBRATED: 'Awaiting HR to finalise this review.',
  FINALISED: '',
}

const RATING_LABELS: Record<number, string> = {
  1: 'Below Expectations',
  2: 'Partially Meets Expectations',
  3: 'Meets Expectations',
  4: 'Exceeds Expectations',
  5: 'Outstanding',
}

const RATING_SCORES = [1, 2, 3, 4, 5]

interface ReviewRating {
  id: number
  competency: string
  score: number
  comments: string | null
}

interface Review {
  id: number
  employee_id: number
  employee_name: string
  performance_cycle_id: number
  cycle_name: string
  reviewer_id: number | null
  reviewer_name: string | null
  state: ReviewState
  self_comments: string | null
  self_rating: number | null
  manager_comments: string | null
  manager_rating: number | null
  calibration_notes: string | null
  final_rating: number | null
  final_rating_label: string | null
  created_at: string
  finalised_at: string | null
  ratings?: ReviewRating[]
}

interface Goal {
  id: number
  employee_id: number
  performance_cycle_id: number
  title: string
  description: string | null
  /** DECIMAL serialised as a string by the API — always parse before arithmetic. */
  weightage: string
  target: string | null
  achievement: string | null
  self_score: number | null
  manager_score: number | null
}

/** Locally edited goal fields, kept as strings so a half-typed number never becomes NaN. */
interface GoalDraft {
  weightage: string
  achievement: string
  self_score: string
  manager_score: string
}

function draftFromGoal(goal: Goal): GoalDraft {
  return {
    weightage: goal.weightage,
    achievement: goal.achievement ?? '',
    self_score: goal.self_score === null ? '' : String(goal.self_score),
    manager_score: goal.manager_score === null ? '' : String(goal.manager_score),
  }
}

function ratingText(score: number | null): string {
  if (score === null) return '—'
  return `${score} — ${RATING_LABELS[score] ?? 'Unknown'}`
}

/**
 * A 1–5 rating selector rendered as real buttons so each option can carry its full label.
 *
 * Clicking the selected pill clears the rating, which is how a rater backs out of a choice
 * without a separate "clear" affordance.
 */
function RatingPicker({
  label,
  value,
  onChange,
  disabled,
}: {
  label: string
  value: number | ''
  onChange: (value: number | '') => void
  disabled?: boolean
}) {
  return (
    <fieldset className="min-w-0">
      <legend className="mb-1.5 block text-meta font-semibold text-stone-700">{label}</legend>
      <div className="flex flex-col gap-1.5">
        {RATING_SCORES.map((score) => {
          const selected = value === score
          return (
            <button
              key={score}
              type="button"
              disabled={disabled}
              aria-pressed={selected}
              onClick={() => onChange(selected ? '' : score)}
              className={`flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-meta font-medium ring-1 ring-inset transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:opacity-50 ${
                selected
                  ? 'bg-brand-50 text-brand-700 ring-brand-300'
                  : 'bg-white text-stone-600 ring-stone-200 hover:bg-stone-50'
              }`}
            >
              <span className="tabular font-bold">{score}</span>
              <span className="truncate">{RATING_LABELS[score]}</span>
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}

/** A compact labelled score select used inside the dense goals table. */
function ScoreSelect({
  value,
  onChange,
  ariaLabel,
}: {
  value: string
  onChange: (value: string) => void
  ariaLabel: string
}) {
  return (
    <select
      className="input tabular w-full py-1 text-meta"
      value={value}
      aria-label={ariaLabel}
      onChange={(event) => onChange(event.target.value)}
    >
      <option value="">—</option>
      {RATING_SCORES.map((score) => (
        <option key={score} value={String(score)}>
          {score} — {RATING_LABELS[score]}
        </option>
      ))}
    </select>
  )
}

export default function PerformanceReview() {
  const { id } = useParams<{ id: string }>()
  const reviewId = Number(id)
  const validId = id !== undefined && id !== '' && Number.isFinite(reviewId)

  const { user, hasRole } = useAuth()
  const toast = useToast()

  const {
    data: review,
    loading,
    error,
    reload,
    setData: setReview,
  } = useFetch<Review>(validId ? `/api/performance/reviews/${reviewId}` : null)

  // The goals query depends on the review payload (employee + cycle), so it stays null —
  // and therefore un-fired — until the review has landed.
  const {
    data: goalsData,
    loading: goalsLoading,
    error: goalsError,
    reload: reloadGoals,
  } = useFetch<Goal[]>(
    review
      ? `/api/performance/goals?employee_id=${review.employee_id}&performance_cycle_id=${review.performance_cycle_id}`
      : null,
    [review?.id],
  )
  const goals = useMemo(() => goalsData ?? [], [goalsData])

  const [runSelf, selfBusy] = useAction()
  const [runManager, managerBusy] = useAction()
  const [runCalibration, calibrationBusy] = useAction()
  const [runTransition, transitionBusy] = useAction()

  const [selfComments, setSelfComments] = useState('')
  const [selfRating, setSelfRating] = useState<number | ''>('')
  const [managerComments, setManagerComments] = useState('')
  const [managerRating, setManagerRating] = useState<number | ''>('')
  const [calibrationNotes, setCalibrationNotes] = useState('')
  const [finalRating, setFinalRating] = useState<number | ''>('')

  const [drafts, setDrafts] = useState<Record<number, GoalDraft>>({})
  const [savingGoalId, setSavingGoalId] = useState<number | null>(null)

  useEffect(() => {
    if (!review) return
    setSelfComments(review.self_comments ?? '')
    setSelfRating(review.self_rating ?? '')
    setManagerComments(review.manager_comments ?? '')
    setManagerRating(review.manager_rating ?? '')
    setCalibrationNotes(review.calibration_notes ?? '')
    setFinalRating(review.final_rating ?? '')
  }, [review])

  useEffect(() => {
    const next: Record<number, GoalDraft> = {}
    for (const goal of goals) next[goal.id] = draftFromGoal(goal)
    setDrafts(next)
  }, [goals])

  const isHr = hasRole(...HR_ROLES)
  const isSelf = review !== null && user?.employee_id === review.employee_id
  const isManager =
    review !== null && (hasRole('MANAGER') || (review.reviewer_id !== null && user?.employee_id === review.reviewer_id))
  const finalised = review?.state === 'FINALISED'

  // Editability mirrors the backend's field-level rules. Read-only actors never see a
  // disabled input pretending to be actionable — they see the value as plain text.
  const canEditSelf = !finalised && (isSelf || isHr)
  const canEditManager = !finalised && (isManager || isHr)
  const canEditCalibration = !finalised && isHr
  const canEditGoalSelf = !finalised && (isSelf || isHr)
  const canEditGoalManager = !finalised && (isManager || isHr)

  // Recomputed on every keystroke from the local drafts, so the total is live rather than
  // a stale echo of the last server response.
  const weightageTotal = useMemo(() => {
    const sum = goals.reduce((total, goal) => {
      const raw = drafts[goal.id]?.weightage ?? goal.weightage
      const parsed = Number.parseFloat(raw)
      return total + (Number.isNaN(parsed) ? 0 : parsed)
    }, 0)
    return Math.round(sum * 100) / 100
  }, [goals, drafts])
  const weightageOk = weightageTotal === 100

  const nextState = review ? NEXT_STATE[review.state] : null
  const isAuthorisedActor = (() => {
    if (!nextState) return false
    if (nextState === 'SELF_ASSESSED') return isSelf
    if (nextState === 'MANAGER_REVIEWED') return isManager
    return isHr
  })()
  // Only the self-assessment gate depends on weightages; later transitions do not.
  const blockedByWeightage = nextState === 'SELF_ASSESSED' && !weightageOk

  function applyReview(updated: Review) {
    setReview(updated)
  }

  async function saveSelf() {
    try {
      const updated = await runSelf(() =>
        api.patch<Review>(`/api/performance/reviews/${reviewId}`, {
          self_comments: selfComments.trim() === '' ? null : selfComments,
          self_rating: selfRating === '' ? null : selfRating,
        }),
      )
      applyReview(updated)
      toast.success('Self-assessment saved')
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  async function saveManager() {
    try {
      const updated = await runManager(() =>
        api.patch<Review>(`/api/performance/reviews/${reviewId}`, {
          manager_comments: managerComments.trim() === '' ? null : managerComments,
          manager_rating: managerRating === '' ? null : managerRating,
        }),
      )
      applyReview(updated)
      toast.success('Manager review saved')
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  async function saveCalibration() {
    try {
      const updated = await runCalibration(() =>
        api.patch<Review>(`/api/performance/reviews/${reviewId}`, {
          calibration_notes: calibrationNotes.trim() === '' ? null : calibrationNotes,
          final_rating: finalRating === '' ? null : finalRating,
        }),
      )
      applyReview(updated)
      toast.success('Calibration saved')
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  async function transition() {
    if (!nextState) return
    try {
      const updated = await runTransition(() =>
        api.post<Review>(`/api/performance/reviews/${reviewId}/transition`, { to_state: nextState }),
      )
      applyReview(updated)
      reloadGoals()
      toast.success(`Review moved to ${STEP_LABELS[STATE_ORDER.indexOf(nextState)]}`)
    } catch (caught) {
      // 409 (illegal transition), 422 (weightage total) and 403 all carry a server `detail`
      // worth reading — never swallow them.
      toast.error(errorMessage(caught))
    }
  }

  async function saveGoal(goal: Goal) {
    const draft = drafts[goal.id]
    if (!draft) return
    const body: Record<string, string | number | null> = {}

    if (canEditGoalSelf) {
      const parsed = Number.parseFloat(draft.weightage)
      if (Number.isNaN(parsed)) {
        toast.error(`Enter a valid weightage for “${goal.title}”`)
        return
      }
      body.weightage = parsed
      body.achievement = draft.achievement.trim() === '' ? null : draft.achievement
      body.self_score = draft.self_score === '' ? null : Number(draft.self_score)
    }
    if (canEditGoalManager) {
      body.manager_score = draft.manager_score === '' ? null : Number(draft.manager_score)
    }

    setSavingGoalId(goal.id)
    try {
      await api.patch<Goal>(`/api/performance/goals/${goal.id}`, body)
      toast.success(`“${goal.title}” updated`)
      reloadGoals()
    } catch (caught) {
      toast.error(errorMessage(caught))
    } finally {
      setSavingGoalId(null)
    }
  }

  function updateDraft(goalId: number, patch: Partial<GoalDraft>) {
    setDrafts((current) => ({
      ...current,
      [goalId]: { ...(current[goalId] ?? { weightage: '0', achievement: '', self_score: '', manager_score: '' }), ...patch },
    }))
  }

  if (!validId) {
    return (
      <>
        <PageHeader
          title="Performance review"
          breadcrumbs={[{ label: 'Performance cycles', to: '/performance/cycles' }, { label: 'Review' }]}
        />
        <div className="card p-6">
          <EmptyState
            title="Invalid review reference"
            description="This URL does not contain a valid review id. Open a review from a performance cycle instead."
          />
        </div>
      </>
    )
  }

  return (
    <>
      <PageHeader
        title={review ? `${review.employee_name} — ${review.cycle_name}` : 'Performance review'}
        description={
          review
            ? `Reviewer: ${review.reviewer_name ?? 'Unassigned'} · Opened ${formatDate(review.created_at)}`
            : undefined
        }
        breadcrumbs={[{ label: 'Performance cycles', to: '/performance/cycles' }, { label: 'Review' }]}
        actions={
          review && nextState && isAuthorisedActor ? (
            <button
              type="button"
              className="btn-primary"
              onClick={transition}
              disabled={transitionBusy || blockedByWeightage}
            >
              {transitionBusy ? 'Working…' : TRANSITION_LABEL[review.state]}
            </button>
          ) : undefined
        }
      />

      <DataState
        loading={loading}
        error={error}
        onRetry={reload}
        isEmpty={!loading && !error && review === null}
        emptyTitle="Review not found"
        emptyDescription="This review may have been removed, or you may not have access to it."
      >
        {review && (
          <>
            <div className="card mb-6 flex flex-col gap-3 p-4">
              <Stepper steps={STEP_LABELS} currentIndex={STATE_ORDER.indexOf(review.state)} />

              {finalised ? (
                <div className="grid grid-cols-1 gap-3 rounded-lg bg-emerald-50 px-3 py-2.5 ring-1 ring-inset ring-emerald-200 sm:grid-cols-3">
                  <Field label="Outcome">
                    <span className="font-semibold text-emerald-800">
                      {review.final_rating_label ??
                        (review.final_rating !== null ? RATING_LABELS[review.final_rating] : 'Not rated')}
                    </span>
                  </Field>
                  <Field label="Final rating">
                    <span className="tabular">{ratingText(review.final_rating)}</span>
                  </Field>
                  <Field label="Finalised">
                    {review.finalised_at ? formatDateTime(review.finalised_at) : '—'}
                  </Field>
                </div>
              ) : nextState && !isAuthorisedActor ? (
                <p className="text-meta text-stone-500">{WAITING_ON[review.state]}</p>
              ) : null}

              {nextState && isAuthorisedActor && blockedByWeightage && (
                <p className="text-meta text-red-700" role="alert">
                  Goal weightages currently total {weightageTotal}%. They must sum to exactly 100%
                  before the self-assessment can be submitted.
                </p>
              )}
            </div>

            <Section
              title="Goals"
              description="Weightages must sum to exactly 100% for this cycle."
            >
              <div
                className={`mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg px-3 py-2.5 ring-1 ring-inset ${
                  weightageOk
                    ? 'bg-emerald-50 text-emerald-800 ring-emerald-200'
                    : 'bg-red-50 text-red-600 ring-red-200'
                }`}
                role="status"
              >
                <span className="text-meta font-semibold">Total weightage</span>
                <span className="tabular text-heading font-bold">
                  {weightageTotal}%{!weightageOk && ' — must equal 100%'}
                </span>
              </div>

              <div className="card overflow-hidden">
                <DataState
                  loading={goalsLoading}
                  error={goalsError}
                  onRetry={reloadGoals}
                  isEmpty={goals.length === 0}
                  emptyTitle="No goals for this cycle"
                  emptyDescription="Goals carry the weightages this review is scored against. None have been set for this employee and cycle."
                >
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[52rem] border-collapse">
                      <thead className="border-b border-stone-200 bg-stone-50/60">
                        <tr>
                          <th className="th">Goal</th>
                          <th className="th text-right">Weightage %</th>
                          <th className="th">Achievement</th>
                          <th className="th">Self score</th>
                          <th className="th">Manager score</th>
                          {(canEditGoalSelf || canEditGoalManager) && <th className="th" />}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-stone-100">
                        {goals.map((goal) => {
                          const draft = drafts[goal.id] ?? draftFromGoal(goal)
                          const saving = savingGoalId === goal.id
                          return (
                            <tr key={goal.id}>
                              <td className="td max-w-xs whitespace-normal align-top">
                                <p className="font-medium text-stone-800">{goal.title}</p>
                                {goal.target && (
                                  <p className="mt-0.5 text-micro text-stone-500">Target: {goal.target}</p>
                                )}
                                {goal.description && (
                                  <p className="mt-0.5 text-micro text-stone-400">{goal.description}</p>
                                )}
                              </td>
                              <td className="td align-top text-right">
                                {canEditGoalSelf ? (
                                  <input
                                    type="number"
                                    min={0}
                                    max={100}
                                    step="0.01"
                                    className="input tabular w-24 py-1 text-right"
                                    value={draft.weightage}
                                    onChange={(event) =>
                                      updateDraft(goal.id, { weightage: event.target.value })
                                    }
                                    aria-label={`Weightage for ${goal.title}`}
                                  />
                                ) : (
                                  <span className="tabular">{goal.weightage}</span>
                                )}
                              </td>
                              <td className="td min-w-[12rem] align-top">
                                {canEditGoalSelf ? (
                                  <input
                                    type="text"
                                    className="input w-full py-1"
                                    value={draft.achievement}
                                    onChange={(event) =>
                                      updateDraft(goal.id, { achievement: event.target.value })
                                    }
                                    aria-label={`Achievement for ${goal.title}`}
                                  />
                                ) : (
                                  <span className="text-stone-600">{goal.achievement || '—'}</span>
                                )}
                              </td>
                              <td className="td min-w-[11rem] align-top">
                                {canEditGoalSelf ? (
                                  <ScoreSelect
                                    value={draft.self_score}
                                    onChange={(value) => updateDraft(goal.id, { self_score: value })}
                                    ariaLabel={`Self score for ${goal.title}`}
                                  />
                                ) : (
                                  <span className="text-stone-600">{ratingText(goal.self_score)}</span>
                                )}
                              </td>
                              <td className="td min-w-[11rem] align-top">
                                {canEditGoalManager ? (
                                  <ScoreSelect
                                    value={draft.manager_score}
                                    onChange={(value) => updateDraft(goal.id, { manager_score: value })}
                                    ariaLabel={`Manager score for ${goal.title}`}
                                  />
                                ) : (
                                  <span className="text-stone-600">{ratingText(goal.manager_score)}</span>
                                )}
                              </td>
                              {(canEditGoalSelf || canEditGoalManager) && (
                                <td className="td align-top text-right">
                                  <button
                                    type="button"
                                    className="btn-secondary"
                                    onClick={() => saveGoal(goal)}
                                    disabled={saving}
                                  >
                                    {saving ? 'Saving…' : 'Save'}
                                  </button>
                                </td>
                              )}
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                </DataState>
              </div>
            </Section>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="card p-4">
                <h2 className="mb-3 text-heading text-stone-900">Self-assessment</h2>
                {canEditSelf ? (
                  <div className="flex flex-col gap-4">
                    <TextArea
                      label="Comments"
                      rows={5}
                      value={selfComments}
                      onChange={(event) => setSelfComments(event.target.value)}
                    />
                    <RatingPicker
                      label="Overall self rating"
                      value={selfRating}
                      onChange={setSelfRating}
                      disabled={selfBusy}
                    />
                    <div className="flex justify-end">
                      <button type="button" className="btn-primary" onClick={saveSelf} disabled={selfBusy}>
                        {selfBusy ? 'Saving…' : 'Save self-assessment'}
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-col gap-3">
                    <Field label="Rating">
                      <span className="tabular">{ratingText(review.self_rating)}</span>
                    </Field>
                    <Field label="Comments">
                      <span className="whitespace-pre-line">
                        {review.self_comments || 'Not yet submitted'}
                      </span>
                    </Field>
                  </div>
                )}
              </div>

              <div className="card p-4">
                <h2 className="mb-3 text-heading text-stone-900">Manager review</h2>
                {canEditManager ? (
                  <div className="flex flex-col gap-4">
                    <TextArea
                      label="Comments"
                      rows={5}
                      value={managerComments}
                      onChange={(event) => setManagerComments(event.target.value)}
                    />
                    <RatingPicker
                      label="Overall manager rating"
                      value={managerRating}
                      onChange={setManagerRating}
                      disabled={managerBusy}
                    />
                    <div className="flex justify-end">
                      <button
                        type="button"
                        className="btn-primary"
                        onClick={saveManager}
                        disabled={managerBusy}
                      >
                        {managerBusy ? 'Saving…' : 'Save manager review'}
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-col gap-3">
                    <Field label="Rating">
                      <span className="tabular">{ratingText(review.manager_rating)}</span>
                    </Field>
                    <Field label="Comments">
                      <span className="whitespace-pre-line">
                        {review.manager_comments || 'Not yet submitted'}
                      </span>
                    </Field>
                  </div>
                )}
              </div>
            </div>

            {isHr && (
              <Section
                title="Calibration & final rating"
                description="Visible to HR only. The final rating is what appears on the employee's record."
                className="mt-6"
              >
                <div className="card p-4">
                  {canEditCalibration ? (
                    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                      <TextArea
                        label="Calibration notes"
                        rows={5}
                        value={calibrationNotes}
                        onChange={(event) => setCalibrationNotes(event.target.value)}
                      />
                      <RatingPicker
                        label="Final rating"
                        value={finalRating}
                        onChange={setFinalRating}
                        disabled={calibrationBusy}
                      />
                      <div className="flex justify-end lg:col-span-2">
                        <button
                          type="button"
                          className="btn-primary"
                          onClick={saveCalibration}
                          disabled={calibrationBusy}
                        >
                          {calibrationBusy ? 'Saving…' : 'Save calibration'}
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <Field label="Final rating">
                        <span className="tabular">
                          {review.final_rating !== null
                            ? `${review.final_rating} — ${review.final_rating_label ?? RATING_LABELS[review.final_rating]}`
                            : 'Pending'}
                        </span>
                      </Field>
                      <Field label="Finalised">
                        {review.finalised_at ? formatDateTime(review.finalised_at) : '—'}
                      </Field>
                      <Field label="Calibration notes">
                        <span className="whitespace-pre-line">{review.calibration_notes || '—'}</span>
                      </Field>
                    </div>
                  )}
                </div>
              </Section>
            )}

            <Section title="Competency ratings" className="mt-6">
              {(review.ratings ?? []).length === 0 ? (
                <div className="card p-6">
                  <EmptyState
                    title="No competency ratings"
                    description="This review has no per-competency scores recorded."
                  />
                </div>
              ) : (
                <div className="card divide-y divide-stone-100">
                  {(review.ratings ?? []).map((rating) => (
                    <div
                      key={rating.id}
                      className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
                    >
                      <div className="min-w-0">
                        <p className="text-body font-medium text-stone-800">{rating.competency}</p>
                        {rating.comments && (
                          <p className="text-meta text-stone-500">{rating.comments}</p>
                        )}
                      </div>
                      <Badge tone="brand">{ratingText(rating.score)}</Badge>
                    </div>
                  ))}
                </div>
              )}
            </Section>
          </>
        )}
      </DataState>
    </>
  )
}

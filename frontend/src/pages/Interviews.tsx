import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { Badge, StatusBadge } from '@/components/Badge'
import { DataState } from '@/components/States'
import { Modal } from '@/components/Modal'
import { FormField, TextInput, Select, Checkbox } from '@/components/FormField'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import type { Page } from '@/lib/api'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { formatDate, formatDateTime, humanise } from '@/lib/format'

interface ApplicationRead {
  id: number
  candidate_name: string | null
  vacancy_title: string | null
}

interface InterviewRead {
  id: number
  application_id: number
  scheduled_at: string
  duration_minutes: number
  mode: string
  location: string | null
  round_number: number
  panel_member_ids: string | null
  status: string
}

interface EmployeeRead {
  id: number
  full_name: string
  job_title: string | null
}

const MODES = [
  { value: 'IN_PERSON', label: 'In person' },
  { value: 'PHONE', label: 'Phone' },
  { value: 'VIDEO', label: 'Video call' },
]

const RECOMMENDATIONS = [
  { value: 'HIRE', label: 'Hire' },
  { value: 'HOLD', label: 'Hold' },
  { value: 'REJECT', label: 'Reject' },
]

const EMPTY_FORM = {
  application_id: '',
  scheduled_at: '',
  duration_minutes: 60,
  mode: 'IN_PERSON',
  location: '',
  round_number: 1,
}

const EMPTY_EVALUATION = {
  technical_score: 5,
  communication_score: 5,
  culture_fit_score: 5,
  overall_score: 5,
  recommendation: 'HOLD',
  comments: '',
}

/** Interview schedule, grouped by date, with panel evaluation capture. */
export default function Interviews() {
  const toast = useToast()
  const { data, loading, error, reload } = useFetch<Page<InterviewRead>>(
    '/api/recruitment/interviews?size=200',
  )
  const { data: applicationPage } = useFetch<Page<ApplicationRead>>(
    '/api/recruitment/applications?size=200',
  )
  const { data: employeePage } = useFetch<Page<EmployeeRead>>('/api/employees?size=200')

  const applicationOptions = useMemo(
    () =>
      (applicationPage?.items ?? []).map((application) => ({
        value: application.id,
        label: `${application.candidate_name ?? `Candidate #${application.id}`} — ${
          application.vacancy_title ?? 'Vacancy'
        }`,
      })),
    [applicationPage],
  )

  const applicationLookup = useMemo(() => {
    const lookup = new Map<number, ApplicationRead>()
    for (const application of applicationPage?.items ?? []) lookup.set(application.id, application)
    return lookup
  }, [applicationPage])

  const employees = employeePage?.items ?? []
  const employeeLookup = useMemo(() => {
    const lookup = new Map<number, EmployeeRead>()
    for (const employee of employees) lookup.set(employee.id, employee)
    return lookup
  }, [employees])

  const [modalOpen, setModalOpen] = useState(false)
  const [form, setForm] = useState(EMPTY_FORM)
  const [panelIds, setPanelIds] = useState<number[]>([])
  const [formError, setFormError] = useState<string | null>(null)
  const [run, busy] = useAction()

  const [evaluatingInterview, setEvaluatingInterview] = useState<InterviewRead | null>(null)
  const [evaluation, setEvaluation] = useState(EMPTY_EVALUATION)
  const [evalError, setEvalError] = useState<string | null>(null)
  const [evalRun, evalBusy] = useAction()

  const interviews = data?.items ?? []

  const groups = useMemo(() => {
    const grouped = new Map<string, InterviewRead[]>()
    for (const interview of interviews) {
      const day = interview.scheduled_at.slice(0, 10)
      const bucket = grouped.get(day) ?? []
      bucket.push(interview)
      grouped.set(day, bucket)
    }
    return Array.from(grouped.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([day, rows]) => [
        day,
        rows.slice().sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at)),
      ] as const)
  }, [interviews])

  function openModal() {
    setForm(EMPTY_FORM)
    setPanelIds([])
    setFormError(null)
    setModalOpen(true)
  }

  function togglePanelMember(id: number) {
    setPanelIds((current) =>
      current.includes(id) ? current.filter((value) => value !== id) : [...current, id],
    )
  }

  async function submitInterview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    if (!form.application_id) {
      setFormError('Choose an application.')
      return
    }
    if (!form.scheduled_at) {
      setFormError('Choose a date and time.')
      return
    }
    try {
      await run(() =>
        api.post('/api/recruitment/interviews', {
          application_id: Number(form.application_id),
          scheduled_at: new Date(form.scheduled_at).toISOString(),
          duration_minutes: form.duration_minutes,
          mode: form.mode,
          location: form.location || null,
          round_number: form.round_number,
          panel_member_ids: panelIds.length ? panelIds.join(',') : null,
        }),
      )
      toast.success('Interview scheduled.')
      setModalOpen(false)
      reload()
    } catch (caught) {
      const message = errorMessage(caught)
      setFormError(message)
      toast.error(message)
    }
  }

  function openEvaluation(interview: InterviewRead) {
    setEvaluatingInterview(interview)
    setEvaluation(EMPTY_EVALUATION)
    setEvalError(null)
  }

  async function submitEvaluation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!evaluatingInterview) return
    setEvalError(null)
    try {
      await evalRun(() =>
        api.post(`/api/recruitment/interviews/${evaluatingInterview.id}/evaluation`, evaluation),
      )
      toast.success('Evaluation recorded.')
      setEvaluatingInterview(null)
      reload()
    } catch (caught) {
      const message = errorMessage(caught)
      setEvalError(message)
      toast.error(message)
    }
  }

  function panelNames(ids: string | null): string {
    if (!ids) return '—'
    return ids
      .split(',')
      .map((raw) => raw.trim())
      .filter(Boolean)
      .map((raw) => employeeLookup.get(Number(raw))?.full_name ?? `#${raw}`)
      .join(', ')
  }

  return (
    <>
      <PageHeader
        title="Interviews"
        description="Interview schedule grouped by date, with panel scoring and hire recommendations."
        actions={
          <button type="button" className="btn-primary" onClick={openModal}>
            Schedule interview
          </button>
        }
      />

      <Section>
        <DataState
          loading={loading}
          error={error}
          onRetry={reload}
          isEmpty={interviews.length === 0}
          emptyTitle="No interviews scheduled"
          emptyDescription="Schedule an interview against an application to see it here."
        >
          <div className="space-y-6">
            {groups.map(([day, rows]) => (
              <div key={day}>
                <p className="label-micro mb-2">{formatDate(day)}</p>
                <div className="space-y-2">
                  {rows.map((interview) => {
                    const application = applicationLookup.get(interview.application_id)
                    return (
                      <div key={interview.id} className="card flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <p className="font-semibold text-stone-800">
                              {application?.candidate_name ?? `Candidate application #${interview.application_id}`}
                            </p>
                            <Badge tone="neutral">Round {interview.round_number}</Badge>
                            <StatusBadge status={interview.status} />
                          </div>
                          <p className="mt-0.5 text-meta text-stone-500">
                            {application?.vacancy_title ?? '—'}
                          </p>
                          <p className="mt-1 text-micro text-stone-500">
                            {formatDateTime(interview.scheduled_at)} · {interview.duration_minutes} min ·{' '}
                            {humanise(interview.mode)}
                            {interview.location ? ` · ${interview.location}` : ''}
                          </p>
                          <p className="mt-0.5 text-micro text-stone-400">
                            Panel: {panelNames(interview.panel_member_ids)}
                          </p>
                        </div>
                        <button
                          type="button"
                          className="btn-secondary shrink-0 px-3 py-1.5 text-micro"
                          onClick={() => openEvaluation(interview)}
                        >
                          Evaluate
                        </button>
                      </div>
                    )
                  })}
                </div>
              </div>
            ))}
          </div>
        </DataState>
      </Section>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Schedule interview"
        description="Scheduling in the past is rejected by the server."
        size="lg"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" form="interview-form" className="btn-primary" disabled={busy}>
              {busy ? 'Scheduling…' : 'Schedule interview'}
            </button>
          </>
        }
      >
        <form id="interview-form" className="space-y-4" onSubmit={submitInterview}>
          <Select
            label="Application"
            required
            placeholder="Select application"
            options={applicationOptions}
            value={form.application_id}
            onChange={(event) => setForm((current) => ({ ...current, application_id: event.target.value }))}
          />
          <div className="grid grid-cols-2 gap-4">
            <FormField label="Date and time" required>
              <input
                type="datetime-local"
                required
                className="input"
                value={form.scheduled_at}
                onChange={(event) => setForm((current) => ({ ...current, scheduled_at: event.target.value }))}
              />
            </FormField>
            <TextInput
              label="Duration (minutes)"
              type="number"
              min={1}
              value={form.duration_minutes}
              onChange={(event) =>
                setForm((current) => ({ ...current, duration_minutes: Number(event.target.value) || 60 }))
              }
            />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <Select
              label="Mode"
              options={MODES}
              value={form.mode}
              onChange={(event) => setForm((current) => ({ ...current, mode: event.target.value }))}
            />
            <TextInput
              label="Round"
              type="number"
              min={1}
              value={form.round_number}
              onChange={(event) =>
                setForm((current) => ({ ...current, round_number: Number(event.target.value) || 1 }))
              }
            />
          </div>
          <TextInput
            label="Location"
            hint="Room, address, or video link."
            value={form.location}
            onChange={(event) => setForm((current) => ({ ...current, location: event.target.value }))}
          />
          <div>
            <p className="mb-1 text-meta font-semibold text-stone-700">Panel members</p>
            <div className="max-h-40 space-y-1.5 overflow-y-auto rounded-lg border border-stone-200 p-2.5">
              {employees.length === 0 && <p className="text-meta text-stone-400">No employees found.</p>}
              {employees.map((employee) => (
                <Checkbox
                  key={employee.id}
                  label={employee.full_name}
                  description={employee.job_title ?? undefined}
                  checked={panelIds.includes(employee.id)}
                  onChange={() => togglePanelMember(employee.id)}
                />
              ))}
            </div>
          </div>
          {formError && (
            <p role="alert" className="text-meta text-red-600">
              {formError}
            </p>
          )}
        </form>
      </Modal>

      <Modal
        open={evaluatingInterview !== null}
        onClose={() => setEvaluatingInterview(null)}
        title="Interview evaluation"
        description={
          evaluatingInterview
            ? `Scoring for ${applicationLookup.get(evaluatingInterview.application_id)?.candidate_name ?? 'this candidate'}`
            : undefined
        }
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setEvaluatingInterview(null)}
              disabled={evalBusy}
            >
              Cancel
            </button>
            <button type="submit" form="evaluation-form" className="btn-primary" disabled={evalBusy}>
              {evalBusy ? 'Saving…' : 'Save evaluation'}
            </button>
          </>
        }
      >
        <form id="evaluation-form" className="space-y-4" onSubmit={submitEvaluation}>
          <div className="grid grid-cols-2 gap-4">
            <TextInput
              label="Technical (0-10)"
              type="number"
              min={0}
              max={10}
              value={evaluation.technical_score}
              onChange={(event) =>
                setEvaluation((current) => ({ ...current, technical_score: Number(event.target.value) || 0 }))
              }
            />
            <TextInput
              label="Communication (0-10)"
              type="number"
              min={0}
              max={10}
              value={evaluation.communication_score}
              onChange={(event) =>
                setEvaluation((current) => ({
                  ...current,
                  communication_score: Number(event.target.value) || 0,
                }))
              }
            />
            <TextInput
              label="Culture fit (0-10)"
              type="number"
              min={0}
              max={10}
              value={evaluation.culture_fit_score}
              onChange={(event) =>
                setEvaluation((current) => ({ ...current, culture_fit_score: Number(event.target.value) || 0 }))
              }
            />
            <TextInput
              label="Overall (0-10)"
              type="number"
              min={0}
              max={10}
              value={evaluation.overall_score}
              onChange={(event) =>
                setEvaluation((current) => ({ ...current, overall_score: Number(event.target.value) || 0 }))
              }
            />
          </div>
          <Select
            label="Recommendation"
            options={RECOMMENDATIONS}
            value={evaluation.recommendation}
            onChange={(event) => setEvaluation((current) => ({ ...current, recommendation: event.target.value }))}
          />
          <FormField label="Comments">
            <textarea
              rows={3}
              className="input resize-y"
              value={evaluation.comments}
              onChange={(event) => setEvaluation((current) => ({ ...current, comments: event.target.value }))}
            />
          </FormField>
          {evalError && (
            <p role="alert" className="text-meta text-red-600">
              {evalError}
            </p>
          )}
        </form>
      </Modal>
    </>
  )
}

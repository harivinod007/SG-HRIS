import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { Avatar, DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { DataState } from '@/components/States'
import { Modal } from '@/components/Modal'
import { TextInput, TextArea } from '@/components/FormField'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import type { Page } from '@/lib/api'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { formatDate } from '@/lib/format'

interface CandidateRead {
  id: number
  first_name: string
  last_name: string
  full_name: string
  email: string
  phone: string | null
  current_employer: string | null
  years_experience: number
  resume_reference: string | null
  notes: string | null
  created_at: string
}

interface ApplicationRead {
  id: number
  candidate_id: number
  candidate_name: string | null
  vacancy_id: number
  vacancy_title: string | null
  stage: string
  applied_on: string
  notes: string | null
}

const STAGES = ['APPLIED', 'SHORTLISTED', 'INTERVIEW', 'OFFER', 'HIRED', 'REJECTED'] as const

const STAGE_LABELS: Record<string, string> = {
  APPLIED: 'Applied',
  SHORTLISTED: 'Shortlisted',
  INTERVIEW: 'Interview',
  OFFER: 'Offer',
  HIRED: 'Hired',
  REJECTED: 'Rejected',
}

const EMPTY_FORM = {
  first_name: '',
  last_name: '',
  email: '',
  phone: '',
  current_employer: '',
  years_experience: 0,
  resume_reference: '',
  notes: '',
}

/** The candidate database and the pipeline kanban across every open application. */
export default function Candidates() {
  const toast = useToast()
  const { data: candidatePage, loading, error, reload } = useFetch<Page<CandidateRead>>(
    '/api/recruitment/candidates?size=200',
  )
  const {
    data: applicationPage,
    loading: applicationsLoading,
    error: applicationsError,
    reload: reloadApplications,
    setData: setApplications,
  } = useFetch<Page<ApplicationRead>>('/api/recruitment/applications?size=200')

  const [modalOpen, setModalOpen] = useState(false)
  const [form, setForm] = useState(EMPTY_FORM)
  const [formError, setFormError] = useState<string | null>(null)
  const [run, busy] = useAction()
  const [movingId, setMovingId] = useState<number | null>(null)

  const candidates = candidatePage?.items ?? []
  const applications = applicationPage?.items ?? []

  const byStage = useMemo(() => {
    const grouped = new Map<string, ApplicationRead[]>()
    for (const stage of STAGES) grouped.set(stage, [])
    for (const application of applications) {
      grouped.get(application.stage)?.push(application)
    }
    return grouped
  }, [applications])

  function openModal() {
    setForm(EMPTY_FORM)
    setFormError(null)
    setModalOpen(true)
  }

  async function submitCandidate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    try {
      await run(() =>
        api.post('/api/recruitment/candidates', {
          first_name: form.first_name,
          last_name: form.last_name,
          email: form.email,
          phone: form.phone || null,
          current_employer: form.current_employer || null,
          years_experience: form.years_experience,
          resume_reference: form.resume_reference || null,
          notes: form.notes || null,
        }),
      )
      toast.success('Candidate added.')
      setModalOpen(false)
      reload()
    } catch (caught) {
      const message = errorMessage(caught)
      setFormError(message)
      toast.error(message)
    }
  }

  async function moveStage(application: ApplicationRead, stage: string) {
    setMovingId(application.id)
    try {
      const updated = await run(() =>
        api.patch<ApplicationRead>(`/api/recruitment/applications/${application.id}`, { stage }),
      )
      // `setData` from useFetch takes a value, not an updater — build the next page from
      // the page we already hold so the board re-renders without a full refetch.
      if (applicationPage) {
        setApplications({
          ...applicationPage,
          items: applicationPage.items.map((item) => (item.id === updated.id ? updated : item)),
        })
      }
      toast.success(`Moved to ${STAGE_LABELS[stage] ?? stage}.`)
    } catch (caught) {
      toast.error(errorMessage(caught))
      reloadApplications()
    } finally {
      setMovingId(null)
    }
  }

  const columns: Column<CandidateRead>[] = [
    {
      key: 'name',
      header: 'Candidate',
      render: (row) => (
        <div className="flex items-center gap-2.5">
          <Avatar name={row.full_name} />
          <div className="min-w-0">
            <p className="truncate font-semibold text-stone-800">{row.full_name}</p>
            <p className="truncate text-micro text-stone-500">{row.email}</p>
          </div>
        </div>
      ),
      sortValue: (row) => row.full_name,
    },
    {
      key: 'employer',
      header: 'Current employer',
      render: (row) => row.current_employer ?? '—',
      sortValue: (row) => row.current_employer ?? '',
      hideOnMobile: true,
    },
    {
      key: 'experience',
      header: 'Experience',
      align: 'right',
      render: (row) => <span className="tabular">{row.years_experience} yrs</span>,
      sortValue: (row) => row.years_experience,
    },
    {
      key: 'created_at',
      header: 'Added',
      render: (row) => formatDate(row.created_at),
      sortValue: (row) => row.created_at,
      hideOnMobile: true,
    },
  ]

  return (
    <>
      <PageHeader
        title="Candidates"
        description="Search the candidate database and move applications through the recruitment pipeline."
        actions={
          <button type="button" className="btn-primary" onClick={openModal}>
            Add candidate
          </button>
        }
      />

      <Section title="Candidate database">
        <DataTable
          rows={candidates}
          columns={columns}
          rowKey={(row) => row.id}
          loading={loading}
          error={error}
          onRetry={reload}
          searchable
          searchPlaceholder="Search name, email or employer…"
          searchFields={(row) => `${row.full_name} ${row.email} ${row.current_employer ?? ''}`}
          emptyTitle="No candidates yet"
          emptyDescription="Add a candidate to start building the pipeline."
        />
      </Section>

      <Section title="Pipeline" description="Move an application to its next stage from the dropdown on each card.">
        <DataState
          loading={applicationsLoading}
          error={applicationsError}
          onRetry={reloadApplications}
          isEmpty={applications.length === 0}
          emptyTitle="No applications yet"
          emptyDescription="Applications appear here once a candidate applies to a published vacancy."
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            {STAGES.map((stage) => (
              <div key={stage} className="min-w-0">
                <div className="mb-2 flex items-center justify-between">
                  <p className="label-micro">{STAGE_LABELS[stage]}</p>
                  <span className="tabular rounded-full bg-stone-100 px-1.5 py-0.5 text-micro font-bold text-stone-600">
                    {byStage.get(stage)?.length ?? 0}
                  </span>
                </div>
                <div className="space-y-2">
                  {(byStage.get(stage) ?? []).map((application) => (
                    <div key={application.id} className="card p-3">
                      <p className="truncate text-meta font-semibold text-stone-800">
                        {application.candidate_name ?? `Candidate #${application.candidate_id}`}
                      </p>
                      <p className="truncate text-micro text-stone-500">
                        {application.vacancy_title ?? `Vacancy #${application.vacancy_id}`}
                      </p>
                      <select
                        className="input mt-2 py-1 text-micro"
                        value={application.stage}
                        disabled={busy && movingId === application.id}
                        aria-label={`Move ${application.candidate_name ?? 'candidate'} to a new stage`}
                        onChange={(event) => moveStage(application, event.target.value)}
                      >
                        {STAGES.map((option) => (
                          <option key={option} value={option}>
                            {STAGE_LABELS[option]}
                          </option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </DataState>
      </Section>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Add candidate"
        description="Email is the dedupe key — a duplicate is rejected with the existing candidate's id."
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" form="candidate-form" className="btn-primary" disabled={busy}>
              {busy ? 'Adding…' : 'Add candidate'}
            </button>
          </>
        }
      >
        <form id="candidate-form" className="space-y-4" onSubmit={submitCandidate}>
          <div className="grid grid-cols-2 gap-4">
            <TextInput
              label="First name"
              required
              value={form.first_name}
              onChange={(event) => setForm((current) => ({ ...current, first_name: event.target.value }))}
            />
            <TextInput
              label="Last name"
              required
              value={form.last_name}
              onChange={(event) => setForm((current) => ({ ...current, last_name: event.target.value }))}
            />
          </div>
          <TextInput
            label="Email"
            type="email"
            required
            value={form.email}
            onChange={(event) => setForm((current) => ({ ...current, email: event.target.value }))}
          />
          <div className="grid grid-cols-2 gap-4">
            <TextInput
              label="Phone"
              value={form.phone}
              onChange={(event) => setForm((current) => ({ ...current, phone: event.target.value }))}
            />
            <TextInput
              label="Years of experience"
              type="number"
              min={0}
              value={form.years_experience}
              onChange={(event) =>
                setForm((current) => ({ ...current, years_experience: Number(event.target.value) || 0 }))
              }
            />
          </div>
          <TextInput
            label="Current employer"
            value={form.current_employer}
            onChange={(event) => setForm((current) => ({ ...current, current_employer: event.target.value }))}
          />
          <TextInput
            label="Resume reference"
            hint="A filename, URL or reference id — the demo does not store bytes."
            value={form.resume_reference}
            onChange={(event) => setForm((current) => ({ ...current, resume_reference: event.target.value }))}
          />
          <TextArea
            label="Notes"
            value={form.notes}
            onChange={(event) => setForm((current) => ({ ...current, notes: event.target.value }))}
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

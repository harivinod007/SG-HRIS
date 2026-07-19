import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { StatusBadge } from '@/components/Badge'
import { DataState } from '@/components/States'
import { Modal } from '@/components/Modal'
import { FormField, TextArea, TextInput, Select } from '@/components/FormField'
import { useToast } from '@/components/Toast'
import { api, withQuery } from '@/lib/api'
import type { Page } from '@/lib/api'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { formatDate } from '@/lib/format'

interface ManpowerRequisitionRead {
  id: number
  reference: string
  job_title: string
  status: string
}

interface VacancyRead {
  id: number
  manpower_requisition_id: number
  title: string
  location: string
  description: string
  requirements: string | null
  status: string
  published_on: string | null
  closes_on: string | null
}

interface ApplicationRead {
  id: number
  vacancy_id: number
}

const EMPTY_FORM = {
  manpower_requisition_id: '',
  title: '',
  location: 'Singapore',
  description: '',
  requirements: '',
  closes_on: '',
}

/** Vacancies published against OPEN requisitions, with a candidate-facing preview. */
export default function Vacancies() {
  const toast = useToast()
  const { data, loading, error, reload } = useFetch<Page<VacancyRead>>(
    '/api/recruitment/vacancies?size=200',
  )
  const openRequisitionsPath = withQuery('/api/recruitment/requisitions', {
    status: 'OPEN',
    size: 100,
  })
  const { data: openRequisitions } = useFetch<Page<ManpowerRequisitionRead>>(openRequisitionsPath)
  const { data: applications } = useFetch<Page<ApplicationRead>>(
    '/api/recruitment/applications?size=200',
  )

  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [modalOpen, setModalOpen] = useState(false)
  const [form, setForm] = useState(EMPTY_FORM)
  const [formError, setFormError] = useState<string | null>(null)
  const [run, busy] = useAction()
  const [publishingId, setPublishingId] = useState<number | null>(null)

  const applicantCounts = useMemo(() => {
    const counts = new Map<number, number>()
    for (const application of applications?.items ?? []) {
      counts.set(application.vacancy_id, (counts.get(application.vacancy_id) ?? 0) + 1)
    }
    return counts
  }, [applications])

  const vacancies = data?.items ?? []
  const selected = vacancies.find((vacancy) => vacancy.id === selectedId) ?? vacancies[0] ?? null

  const requisitionOptions = useMemo(
    () =>
      (openRequisitions?.items ?? []).map((requisition) => ({
        value: requisition.id,
        label: `${requisition.reference} — ${requisition.job_title}`,
      })),
    [openRequisitions],
  )

  function openModal() {
    setForm(EMPTY_FORM)
    setFormError(null)
    setModalOpen(true)
  }

  async function submitVacancy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    if (!form.manpower_requisition_id) {
      setFormError('Choose an OPEN requisition.')
      return
    }
    try {
      await run(() =>
        api.post('/api/recruitment/vacancies', {
          manpower_requisition_id: Number(form.manpower_requisition_id),
          title: form.title,
          location: form.location || 'Singapore',
          description: form.description,
          requirements: form.requirements || null,
          closes_on: form.closes_on || null,
        }),
      )
      toast.success('Vacancy created in DRAFT status.')
      setModalOpen(false)
      reload()
    } catch (caught) {
      const message = errorMessage(caught)
      setFormError(message)
      toast.error(message)
    }
  }

  async function publish(id: number) {
    setPublishingId(id)
    try {
      await run(() => api.post(`/api/recruitment/vacancies/${id}/publish`))
      toast.success('Vacancy published.')
      reload()
    } catch (caught) {
      toast.error(errorMessage(caught))
    } finally {
      setPublishingId(null)
    }
  }

  return (
    <>
      <PageHeader
        title="Vacancies"
        description="Vacancies open against approved requisitions, ready to publish and receive applications."
        actions={
          <button
            type="button"
            className="btn-primary"
            onClick={openModal}
            disabled={requisitionOptions.length === 0}
          >
            Create vacancy
          </button>
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
        <Section className="lg:col-span-3" title="Postings">
          <DataState
            loading={loading}
            error={error}
            onRetry={reload}
            isEmpty={vacancies.length === 0}
            emptyTitle="No vacancies yet"
            emptyDescription="Create a vacancy against an OPEN requisition to begin recruiting."
          >
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {vacancies.map((vacancy) => (
                <button
                  key={vacancy.id}
                  type="button"
                  onClick={() => setSelectedId(vacancy.id)}
                  className={`card p-4 text-left transition-colors hover:border-brand-300 hover:bg-brand-50/40 ${
                    selected?.id === vacancy.id ? 'border-brand-400 ring-1 ring-brand-300' : ''
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-body font-semibold text-stone-900">{vacancy.title}</p>
                    <StatusBadge status={vacancy.status} />
                  </div>
                  <p className="mt-1 text-meta text-stone-500">{vacancy.location}</p>
                  <dl className="mt-3 grid grid-cols-2 gap-2 text-micro text-stone-500">
                    <div>
                      <dt className="label-micro">Applicants</dt>
                      <dd className="tabular text-stone-800">{applicantCounts.get(vacancy.id) ?? 0}</dd>
                    </div>
                    <div>
                      <dt className="label-micro">Closes</dt>
                      <dd className="text-stone-800">{formatDate(vacancy.closes_on)}</dd>
                    </div>
                    <div>
                      <dt className="label-micro">Published</dt>
                      <dd className="text-stone-800">{formatDate(vacancy.published_on)}</dd>
                    </div>
                  </dl>
                  {vacancy.status === 'DRAFT' && (
                    <button
                      type="button"
                      className="btn-secondary mt-3 w-full justify-center py-1.5 text-micro"
                      disabled={busy && publishingId === vacancy.id}
                      onClick={(event) => {
                        event.stopPropagation()
                        publish(vacancy.id)
                      }}
                    >
                      {busy && publishingId === vacancy.id ? 'Publishing…' : 'Publish'}
                    </button>
                  )}
                </button>
              ))}
            </div>
          </DataState>
        </Section>

        <Section
          className="lg:col-span-2"
          title="Public preview"
          description="How this posting reads to a candidate."
        >
          {selected ? (
            <article className="card border-stone-200 p-6">
              <p className="label-micro text-brand-600">Singapore Red Cross Society</p>
              <h3 className="mt-1 text-title text-stone-900">{selected.title}</h3>
              <p className="mt-0.5 text-meta text-stone-500">{selected.location}</p>
              <div className="mt-4 border-t border-stone-200 pt-4">
                <p className="label-micro">About the role</p>
                <p className="mt-1.5 whitespace-pre-wrap text-body text-stone-700">{selected.description}</p>
              </div>
              {selected.requirements && (
                <div className="mt-4 border-t border-stone-200 pt-4">
                  <p className="label-micro">Requirements</p>
                  <p className="mt-1.5 whitespace-pre-wrap text-body text-stone-700">
                    {selected.requirements}
                  </p>
                </div>
              )}
              <div className="mt-4 flex items-center justify-between border-t border-stone-200 pt-4 text-micro text-stone-400">
                <span>
                  Closing {formatDate(selected.closes_on) === '—' ? 'when filled' : formatDate(selected.closes_on)}
                </span>
                <StatusBadge status={selected.status} />
              </div>
            </article>
          ) : (
            <div className="card p-6 text-center text-meta text-stone-500">
              Select a vacancy to preview its posting.
            </div>
          )}
        </Section>
      </div>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Create vacancy"
        description="Vacancies may only be created against an OPEN requisition."
        size="lg"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" form="vacancy-form" className="btn-primary" disabled={busy}>
              {busy ? 'Creating…' : 'Create vacancy'}
            </button>
          </>
        }
      >
        <form id="vacancy-form" className="space-y-4" onSubmit={submitVacancy}>
          <Select
            label="Requisition"
            required
            placeholder={requisitionOptions.length ? 'Select an OPEN requisition' : 'No OPEN requisitions available'}
            options={requisitionOptions}
            value={form.manpower_requisition_id}
            onChange={(event) =>
              setForm((current) => ({ ...current, manpower_requisition_id: event.target.value }))
            }
          />
          <TextInput
            label="Posting title"
            required
            value={form.title}
            onChange={(event) => setForm((current) => ({ ...current, title: event.target.value }))}
          />
          <TextInput
            label="Location"
            value={form.location}
            onChange={(event) => setForm((current) => ({ ...current, location: event.target.value }))}
          />
          <TextArea
            label="Description"
            required
            hint="Shown to candidates in the public preview."
            value={form.description}
            onChange={(event) => setForm((current) => ({ ...current, description: event.target.value }))}
          />
          <TextArea
            label="Requirements"
            value={form.requirements}
            onChange={(event) => setForm((current) => ({ ...current, requirements: event.target.value }))}
          />
          <FormField label="Closing date">
            <input
              type="date"
              className="input"
              value={form.closes_on}
              onChange={(event) => setForm((current) => ({ ...current, closes_on: event.target.value }))}
            />
          </FormField>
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

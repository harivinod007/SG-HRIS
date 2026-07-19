import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { StatusBadge } from '@/components/Badge'
import { Modal, ConfirmDialog } from '@/components/Modal'
import { FormField, TextInput, TextArea, Select, MoneyInput } from '@/components/FormField'
import { SegmentedControl } from '@/components/Tabs'
import { StatCard, Field } from '@/components/StatCard'
import { DataState } from '@/components/States'
import { useToast } from '@/components/Toast'
import { api, withQuery } from '@/lib/api'
import type { Page } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { formatDate, formatDateTime, formatMoney, humanise } from '@/lib/format'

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

interface DepartmentRead {
  id: number
  name: string
  code: string
}

interface EmployeeRead {
  id: number
  staff_no: string
  full_name: string
  job_title: string | null
  department_name: string | null
  join_date: string | null
  status: string
}

interface OfferRead {
  id: number
  application_id: number
  job_title: string
  department_id: number | null
  /** Integer cents — render only through formatMoney, never divided inline. */
  offered_salary: number
  employment_type: string
  proposed_start_date: string
  status: string
  sent_at: string | null
  responded_at: string | null
  created_employee_id: number | null
  notes: string | null
}

interface OfferAcceptResult {
  offer: OfferRead
  employee_id: number
  lifecycle_case_id: number
}

const EMPLOYMENT_TYPES = [
  { value: 'FULL_TIME', label: 'Full time' },
  { value: 'PART_TIME', label: 'Part time' },
  { value: 'CONTRACT', label: 'Contract' },
  { value: 'INTERN', label: 'Intern' },
]

const STATUS_FILTERS = [
  { value: '', label: 'All' },
  { value: 'DRAFT', label: 'Draft' },
  { value: 'SENT', label: 'Sent' },
  { value: 'ACCEPTED', label: 'Accepted' },
  { value: 'DECLINED', label: 'Declined' },
  { value: 'WITHDRAWN', label: 'Withdrawn' },
]

const EMPTY_FORM = {
  application_id: '',
  job_title: '',
  department_id: '',
  offered_salary: 0,
  employment_type: 'FULL_TIME',
  proposed_start_date: '',
  notes: '',
}

const PAGE_SIZE = 20

/** Build the count-only path for one offer status (size=1, we only read `total`). */
function countPath(status: string): string {
  return withQuery('/api/recruitment/offers', { status, page: 1, size: 1 })
}

/**
 * Offers — draft, send and settle letters of offer.
 *
 * Acceptance is the seam between recruitment and the employee record: POST accept mints a
 * real employee plus an onboarding lifecycle case, both of which are fetched back and shown
 * so the user can see exactly what the action created rather than a bare success toast.
 */
export default function Offers() {
  const toast = useToast()
  const { hasRole } = useAuth()
  const canManage = hasRole('ADMIN', 'HR_MANAGER')

  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)

  const listPath = withQuery('/api/recruitment/offers', { status, page, size: PAGE_SIZE })
  const { data, loading, error, reload } = useFetch<Page<OfferRead>>(listPath, [listPath])

  // Count-only fetches: the tiles must stay true even when the table is filtered or paged.
  const draftCount = useFetch<Page<OfferRead>>(countPath('DRAFT'))
  const sentCount = useFetch<Page<OfferRead>>(countPath('SENT'))
  const acceptedCount = useFetch<Page<OfferRead>>(countPath('ACCEPTED'))
  const declinedCount = useFetch<Page<OfferRead>>(countPath('DECLINED'))

  const { data: applicationPage } = useFetch<Page<ApplicationRead>>(
    '/api/recruitment/applications?size=200',
  )
  const { data: departments } = useFetch<DepartmentRead[]>('/api/departments')

  const offers = useMemo(() => data?.items ?? [], [data])

  const applicationLookup = useMemo(() => {
    const lookup = new Map<number, ApplicationRead>()
    for (const application of applicationPage?.items ?? []) lookup.set(application.id, application)
    return lookup
  }, [applicationPage])

  const departmentLookup = useMemo(() => {
    const lookup = new Map<number, string>()
    for (const department of departments ?? []) lookup.set(department.id, department.name)
    return lookup
  }, [departments])

  const applicationOptions = useMemo(
    () =>
      (applicationPage?.items ?? []).map((application) => ({
        value: application.id,
        label: `${application.candidate_name ?? `Candidate #${application.candidate_id}`} — ${
          application.vacancy_title ?? `Vacancy #${application.vacancy_id}`
        }`,
      })),
    [applicationPage],
  )

  const departmentOptions = useMemo(
    () => (departments ?? []).map((department) => ({ value: department.id, label: department.name })),
    [departments],
  )

  const [modalOpen, setModalOpen] = useState(false)
  const [form, setForm] = useState(EMPTY_FORM)
  const [formError, setFormError] = useState<string | null>(null)
  const [runCreate, creating] = useAction()

  const [previewId, setPreviewId] = useState<number | null>(null)
  const [declineTarget, setDeclineTarget] = useState<OfferRead | null>(null)
  const [actingId, setActingId] = useState<number | null>(null)
  const [runAction, acting] = useAction()
  const [acceptResult, setAcceptResult] = useState<OfferAcceptResult | null>(null)

  const preview = offers.find((offer) => offer.id === previewId) ?? null

  // Only fetched once an acceptance has actually happened — dependent query, hence the null.
  const createdEmployee = useFetch<EmployeeRead>(
    acceptResult ? `/api/employees/${acceptResult.employee_id}` : null,
    [acceptResult?.employee_id],
  )

  /** Reload the table and every status tile after a mutation changes offer state. */
  function reloadAll() {
    reload()
    draftCount.reload()
    sentCount.reload()
    acceptedCount.reload()
    declinedCount.reload()
  }

  /** Resolve the candidate's display name for an offer, falling back to the application id. */
  function candidateNameFor(offer: OfferRead): string {
    return (
      applicationLookup.get(offer.application_id)?.candidate_name ??
      `Application #${offer.application_id}`
    )
  }

  function departmentNameFor(offer: OfferRead): string {
    if (offer.department_id === null) return '—'
    return departmentLookup.get(offer.department_id) ?? `Department #${offer.department_id}`
  }

  function openModal() {
    setForm(EMPTY_FORM)
    setFormError(null)
    setModalOpen(true)
  }

  function changeStatus(next: string) {
    setStatus(next)
    setPage(1)
  }

  async function submitOffer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    if (!form.application_id) {
      setFormError('Choose an application.')
      return
    }
    try {
      await runCreate(() =>
        api.post<OfferRead>('/api/recruitment/offers', {
          application_id: Number(form.application_id),
          job_title: form.job_title,
          department_id: form.department_id ? Number(form.department_id) : null,
          offered_salary: form.offered_salary,
          employment_type: form.employment_type,
          proposed_start_date: form.proposed_start_date,
          notes: form.notes || null,
        }),
      )
      toast.success('Offer drafted.')
      setModalOpen(false)
      reloadAll()
    } catch (caught) {
      const message = errorMessage(caught)
      setFormError(message)
      toast.error(message)
    }
  }

  async function send(offer: OfferRead) {
    setActingId(offer.id)
    try {
      await runAction(() => api.post<OfferRead>(`/api/recruitment/offers/${offer.id}/send`))
      toast.success(`Offer sent to ${candidateNameFor(offer)}.`)
      reloadAll()
    } catch (caught) {
      toast.error(errorMessage(caught))
    } finally {
      setActingId(null)
    }
  }

  async function accept(offer: OfferRead) {
    setActingId(offer.id)
    try {
      const result = await runAction(() =>
        api.post<OfferAcceptResult>(`/api/recruitment/offers/${offer.id}/accept`),
      )
      setAcceptResult(result)
      setPreviewId(null)
      toast.success('Offer accepted — employee record and onboarding case created.')
      reloadAll()
    } catch (caught) {
      toast.error(errorMessage(caught))
    } finally {
      setActingId(null)
    }
  }

  async function confirmDecline() {
    if (!declineTarget) return
    const offer = declineTarget
    setActingId(offer.id)
    try {
      await runAction(() => api.post<OfferRead>(`/api/recruitment/offers/${offer.id}/decline`))
      toast.success('Offer recorded as declined.')
      setDeclineTarget(null)
      reloadAll()
    } catch (caught) {
      toast.error(errorMessage(caught))
    } finally {
      setActingId(null)
    }
  }

  const columns: Column<OfferRead>[] = [
    {
      key: 'candidate',
      header: 'Candidate',
      render: (row) => (
        <div className="min-w-0">
          <p className="truncate font-semibold text-stone-800">{candidateNameFor(row)}</p>
          <p className="truncate text-micro text-stone-500">
            {row.job_title} · {humanise(row.employment_type)}
          </p>
        </div>
      ),
      sortValue: (row) => candidateNameFor(row),
    },
    {
      key: 'salary',
      header: 'Offered salary',
      align: 'right',
      render: (row) => <span className="tabular">{formatMoney(row.offered_salary)}</span>,
      sortValue: (row) => row.offered_salary,
    },
    {
      key: 'start',
      header: 'Proposed start',
      render: (row) => <span className="tabular">{formatDate(row.proposed_start_date)}</span>,
      sortValue: (row) => row.proposed_start_date,
      hideOnMobile: true,
    },
    {
      key: 'status',
      header: 'Status',
      render: (row) => <StatusBadge status={row.status} />,
      sortValue: (row) => row.status,
    },
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (row) => {
        const busyRow = acting && actingId === row.id
        return (
          <div className="flex flex-wrap justify-end gap-1.5">
            <button
              type="button"
              className="btn-ghost px-2.5 py-1 text-micro"
              onClick={(event) => {
                event.stopPropagation()
                setPreviewId(row.id)
              }}
            >
              Letter
            </button>
            {canManage && row.status === 'DRAFT' && (
              <button
                type="button"
                className="btn-secondary px-2.5 py-1 text-micro"
                disabled={busyRow}
                onClick={(event) => {
                  event.stopPropagation()
                  void send(row)
                }}
              >
                {busyRow ? 'Sending…' : 'Send'}
              </button>
            )}
            {canManage && row.status === 'SENT' && (
              <>
                <button
                  type="button"
                  className="btn-primary px-2.5 py-1 text-micro"
                  disabled={busyRow}
                  onClick={(event) => {
                    event.stopPropagation()
                    void accept(row)
                  }}
                >
                  {busyRow ? 'Working…' : 'Accept'}
                </button>
                <button
                  type="button"
                  className="btn-ghost px-2.5 py-1 text-micro text-red-600"
                  disabled={busyRow}
                  onClick={(event) => {
                    event.stopPropagation()
                    setDeclineTarget(row)
                  }}
                >
                  Decline
                </button>
              </>
            )}
          </div>
        )
      },
    },
  ]

  return (
    <>
      <PageHeader
        title="Offers"
        description="Draft, send and settle letters of offer. Acceptance creates the employee record and opens an onboarding case."
        actions={
          canManage && (
            <button type="button" className="btn-primary" onClick={openModal}>
              Draft offer
            </button>
          )
        }
      />

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard
          label="Draft"
          value={draftCount.data?.total ?? '—'}
          hint="Not yet issued"
          tone="neutral"
        />
        <StatCard
          label="Sent"
          value={sentCount.data?.total ?? '—'}
          hint="Awaiting candidate"
          tone="info"
        />
        <StatCard
          label="Accepted"
          value={acceptedCount.data?.total ?? '—'}
          hint="Employee created"
          tone="success"
        />
        <StatCard
          label="Declined"
          value={declinedCount.data?.total ?? '—'}
          hint="Closed unfilled"
          tone="danger"
        />
      </div>

      <Section
        title="Offer register"
        description="Click a row to read the letter as the candidate receives it."
      >
        <DataTable
          rows={offers}
          columns={columns}
          rowKey={(row) => row.id}
          loading={loading}
          error={error}
          onRetry={reload}
          onRowClick={(row) => setPreviewId(row.id)}
          searchable
          searchPlaceholder="Search candidate or job title…"
          searchFields={(row) => `${candidateNameFor(row)} ${row.job_title}`}
          toolbar={
            <SegmentedControl options={STATUS_FILTERS} value={status} onChange={changeStatus} />
          }
          emptyTitle={status ? `No ${humanise(status).toLowerCase()} offers` : 'No offers yet'}
          emptyDescription={
            status
              ? 'Clear the status filter to see the rest of the register.'
              : 'Draft an offer against an interviewed application to start the chain.'
          }
          page={page}
          size={PAGE_SIZE}
          total={data?.total}
          onPageChange={setPage}
        />
      </Section>

      {/* ---- Offer letter preview ------------------------------------------------ */}
      <Modal
        open={preview !== null}
        onClose={() => setPreviewId(null)}
        title="Letter of offer"
        size="lg"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setPreviewId(null)}>
              Close
            </button>
            {canManage && preview?.status === 'DRAFT' && (
              <button
                type="button"
                className="btn-primary"
                disabled={acting}
                onClick={() => void send(preview)}
              >
                {acting ? 'Sending…' : 'Send to candidate'}
              </button>
            )}
          </>
        }
      >
        {preview && (
          <article className="text-stone-700">
            <header className="border-b-2 border-brand-500 pb-3">
              <p className="text-title text-stone-900">Singapore Red Cross Society</p>
              <p className="text-micro uppercase tracking-wide text-stone-500">
                Human Resources · Letter of Offer
              </p>
            </header>

            <p className="mt-5 text-meta text-stone-500">
              {preview.sent_at ? `Issued ${formatDate(preview.sent_at)}` : 'Draft — not yet issued'}
            </p>
            <p className="mt-3 text-body">Dear {candidateNameFor(preview)},</p>
            <p className="mt-3 text-body">
              We are pleased to offer you the position of <strong>{preview.job_title}</strong> with
              the Singapore Red Cross Society on a{' '}
              {humanise(preview.employment_type).toLowerCase()} basis, commencing{' '}
              <strong>{formatDate(preview.proposed_start_date)}</strong>.
            </p>

            <dl className="mt-5 grid grid-cols-1 gap-4 border-t border-stone-200 pt-4 sm:grid-cols-2">
              <Field label="Department">{departmentNameFor(preview)}</Field>
              <Field label="Employment type">{humanise(preview.employment_type)}</Field>
              <Field label="Monthly salary">
                <span className="tabular">{formatMoney(preview.offered_salary)}</span>
              </Field>
              <Field label="Proposed start date">{formatDate(preview.proposed_start_date)}</Field>
              <Field label="Status">
                <StatusBadge status={preview.status} />
              </Field>
              <Field label="Candidate response">
                {preview.responded_at ? formatDateTime(preview.responded_at) : 'Awaiting reply'}
              </Field>
            </dl>

            {preview.notes && (
              <p className="mt-4 whitespace-pre-wrap border-t border-stone-200 pt-4 text-meta text-stone-600">
                {preview.notes}
              </p>
            )}

            <p className="mt-6 text-micro text-stone-400">
              This offer is issued subject to the Society's standard terms of employment and to
              satisfactory pre-employment checks.
            </p>
          </article>
        )}
      </Modal>

      {/* ---- Acceptance result: the employee and onboarding case just created ----- */}
      <Modal
        open={acceptResult !== null}
        onClose={() => setAcceptResult(null)}
        title="Offer accepted"
        description="The candidate is now an employee and an onboarding case has been opened."
        footer={
          <>
            <Link to="/lifecycle/onboarding" className="btn-secondary">
              View onboarding
            </Link>
            {acceptResult && (
              <Link to={`/employees/${acceptResult.employee_id}`} className="btn-primary">
                Open employee record
              </Link>
            )}
          </>
        }
      >
        {acceptResult && (
          <div className="space-y-4">
            <DataState
              loading={createdEmployee.loading}
              error={createdEmployee.error}
              isEmpty={!createdEmployee.loading && !createdEmployee.error && !createdEmployee.data}
              onRetry={createdEmployee.reload}
              emptyTitle="Employee record unavailable"
              emptyDescription={`The offer was accepted, but employee #${acceptResult.employee_id} could not be loaded.`}
            >
              {createdEmployee.data && (
                <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <Field label="Staff number">
                    <span className="tabular">{createdEmployee.data.staff_no}</span>
                  </Field>
                  <Field label="Full name">{createdEmployee.data.full_name}</Field>
                  <Field label="Job title">{createdEmployee.data.job_title ?? '—'}</Field>
                  <Field label="Department">{createdEmployee.data.department_name ?? '—'}</Field>
                  <Field label="Join date">{formatDate(createdEmployee.data.join_date)}</Field>
                  <Field label="Employee status">
                    <StatusBadge status={createdEmployee.data.status} />
                  </Field>
                </dl>
              )}
            </DataState>

            <div className="rounded-card border border-stone-200 bg-stone-50/60 p-3">
              <p className="label-micro">Onboarding case</p>
              <p className="tabular mt-1 text-body text-stone-800">
                Case #{acceptResult.lifecycle_case_id}
              </p>
              <p className="mt-1 text-micro text-stone-500">
                Opened automatically for {candidateNameFor(acceptResult.offer)} with a proposed
                start of {formatDate(acceptResult.offer.proposed_start_date)}.
              </p>
            </div>
          </div>
        )}
      </Modal>

      {/* ---- Decline confirmation ------------------------------------------------- */}
      <ConfirmDialog
        open={declineTarget !== null}
        onClose={() => setDeclineTarget(null)}
        onConfirm={() => void confirmDecline()}
        title="Record decline"
        message={
          declineTarget
            ? `Record that ${candidateNameFor(declineTarget)} declined the ${declineTarget.job_title} offer? The offer closes and no employee record is created.`
            : ''
        }
        confirmLabel="Record decline"
        tone="danger"
        busy={acting}
      />

      {/* ---- Draft offer ---------------------------------------------------------- */}
      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Draft offer"
        description="Creates the offer in DRAFT. It reaches the candidate only once you send it."
        size="lg"
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setModalOpen(false)}
              disabled={creating}
            >
              Cancel
            </button>
            <button type="submit" form="offer-form" className="btn-primary" disabled={creating}>
              {creating ? 'Drafting…' : 'Draft offer'}
            </button>
          </>
        }
      >
        <form id="offer-form" className="space-y-4" onSubmit={submitOffer}>
          <Select
            label="Application"
            required
            placeholder="Select application"
            options={applicationOptions}
            value={form.application_id}
            onChange={(event) =>
              setForm((current) => ({ ...current, application_id: event.target.value }))
            }
          />
          <TextInput
            label="Job title"
            required
            value={form.job_title}
            onChange={(event) => setForm((current) => ({ ...current, job_title: event.target.value }))}
          />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Select
              label="Department"
              placeholder="Optional"
              options={departmentOptions}
              value={form.department_id}
              onChange={(event) =>
                setForm((current) => ({ ...current, department_id: event.target.value }))
              }
            />
            <Select
              label="Employment type"
              required
              options={EMPLOYMENT_TYPES}
              value={form.employment_type}
              onChange={(event) =>
                setForm((current) => ({ ...current, employment_type: event.target.value }))
              }
            />
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <MoneyInput
              label="Offered salary"
              required
              hint="Monthly gross"
              valueCents={form.offered_salary}
              onChangeCents={(cents) => setForm((current) => ({ ...current, offered_salary: cents }))}
            />
            <FormField label="Proposed start date" required>
              <input
                type="date"
                required
                className="input"
                value={form.proposed_start_date}
                onChange={(event) =>
                  setForm((current) => ({ ...current, proposed_start_date: event.target.value }))
                }
              />
            </FormField>
          </div>
          <TextArea
            label="Notes"
            hint="Appears at the foot of the letter."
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

import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { Badge, StatusBadge } from '@/components/Badge'
import { Modal } from '@/components/Modal'
import { FormField, TextInput, TextArea, Select, MoneyInput } from '@/components/FormField'
import { Stepper } from '@/components/Tabs'
import { useToast } from '@/components/Toast'
import { api, withQuery } from '@/lib/api'
import type { Page } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { formatDate, formatMoney, humanise } from '@/lib/format'

interface DepartmentRead {
  id: number
  name: string
  code: string
}

interface ManpowerRequisitionRead {
  id: number
  reference: string
  department_id: number
  department_name: string | null
  job_title: string
  headcount: number
  employment_type: string
  justification: string
  budget_min: number
  budget_max: number
  status: string
  raised_by_id: number | null
  approved_by_id: number | null
  created_at: string
}

const APPROVAL_STEPS = ['RAISED', 'MANAGER_APPROVED', 'HR_APPROVED', 'OPEN']
const EMPLOYMENT_TYPES = [
  { value: 'FULL_TIME', label: 'Full time' },
  { value: 'PART_TIME', label: 'Part time' },
  { value: 'CONTRACT', label: 'Contract' },
  { value: 'INTERN', label: 'Intern' },
]

const EMPTY_FORM = {
  department_id: '',
  job_title: '',
  headcount: 1,
  employment_type: 'FULL_TIME',
  justification: '',
  budget_min: 0,
  budget_max: 0,
}

/** Manpower requisitions with the RAISED -> MANAGER_APPROVED -> HR_APPROVED -> OPEN chain. */
export default function Requisitions() {
  const toast = useToast()
  const { hasRole } = useAuth()
  const [page, setPage] = useState(1)
  const size = 20

  const listPath = withQuery('/api/recruitment/requisitions', { page, size })
  const { data, loading, error, reload } = useFetch<Page<ManpowerRequisitionRead>>(listPath, [
    listPath,
  ])
  const { data: departments } = useFetch<DepartmentRead[]>('/api/departments')

  const [modalOpen, setModalOpen] = useState(false)
  const [form, setForm] = useState(EMPTY_FORM)
  const [formError, setFormError] = useState<string | null>(null)
  const [run, busy] = useAction()

  const [rejectId, setRejectId] = useState<number | null>(null)
  const [rejectReason, setRejectReason] = useState('')
  const [rejectRun, rejectBusy] = useAction()

  const [approvingId, setApprovingId] = useState<number | null>(null)

  const canManage = hasRole('ADMIN', 'HR_MANAGER', 'HR_EXEC', 'MANAGER')

  const departmentOptions = useMemo(
    () => (departments ?? []).map((department) => ({ value: department.id, label: department.name })),
    [departments],
  )

  function openModal() {
    setForm(EMPTY_FORM)
    setFormError(null)
    setModalOpen(true)
  }

  async function submitRequisition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    if (!form.department_id) {
      setFormError('Choose a department.')
      return
    }
    try {
      await run(() =>
        api.post('/api/recruitment/requisitions', {
          department_id: Number(form.department_id),
          job_title: form.job_title,
          headcount: form.headcount,
          employment_type: form.employment_type,
          justification: form.justification,
          budget_min: form.budget_min,
          budget_max: form.budget_max,
        }),
      )
      toast.success('Requisition raised.')
      setModalOpen(false)
      reload()
    } catch (caught) {
      const message = errorMessage(caught)
      setFormError(message)
      toast.error(message)
    }
  }

  async function approve(id: number) {
    setApprovingId(id)
    try {
      await run(() => api.post(`/api/recruitment/requisitions/${id}/approve`))
      toast.success('Requisition advanced to the next approval stage.')
      reload()
    } catch (caught) {
      toast.error(errorMessage(caught))
    } finally {
      setApprovingId(null)
    }
  }

  function openReject(id: number) {
    setRejectId(id)
    setRejectReason('')
  }

  async function submitReject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (rejectId === null) return
    try {
      await rejectRun(() =>
        api.post(`/api/recruitment/requisitions/${rejectId}/reject`, { reason: rejectReason }),
      )
      toast.success('Requisition rejected.')
      setRejectId(null)
      reload()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  const columns: Column<ManpowerRequisitionRead>[] = [
    {
      key: 'reference',
      header: 'Reference',
      render: (row) => (
        <div>
          <p className="font-semibold text-stone-800">{row.reference}</p>
          <p className="text-micro text-stone-500">{row.department_name ?? '—'}</p>
        </div>
      ),
      sortValue: (row) => row.reference,
    },
    {
      key: 'job_title',
      header: 'Role',
      render: (row) => (
        <div>
          <p className="text-stone-800">{row.job_title}</p>
          <p className="text-micro text-stone-500">
            {row.headcount} headcount · {humanise(row.employment_type)}
          </p>
        </div>
      ),
      sortValue: (row) => row.job_title,
    },
    {
      key: 'budget',
      header: 'Budget',
      align: 'right',
      render: (row) => (
        <span className="tabular">
          {formatMoney(row.budget_min)} – {formatMoney(row.budget_max)}
        </span>
      ),
      hideOnMobile: true,
    },
    {
      key: 'progress',
      header: 'Approval chain',
      render: (row) => {
        if (row.status === 'REJECTED' || row.status === 'CLOSED') {
          return <StatusBadge status={row.status} />
        }
        const currentIndex = APPROVAL_STEPS.indexOf(row.status)
        return <Stepper steps={APPROVAL_STEPS} currentIndex={currentIndex === -1 ? 0 : currentIndex} />
      },
    },
    {
      key: 'created_at',
      header: 'Raised',
      render: (row) => formatDate(row.created_at),
      hideOnMobile: true,
    },
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (row) => {
        if (!canManage) return null
        const advanceable = row.status !== 'OPEN' && row.status !== 'REJECTED' && row.status !== 'CLOSED'
        if (!advanceable) return null
        return (
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className="btn-secondary px-2.5 py-1 text-micro"
              disabled={busy && approvingId === row.id}
              onClick={() => approve(row.id)}
            >
              {busy && approvingId === row.id ? 'Approving…' : 'Approve'}
            </button>
            <button
              type="button"
              className="btn-ghost px-2.5 py-1 text-micro text-red-600"
              onClick={() => openReject(row.id)}
            >
              Reject
            </button>
          </div>
        )
      },
    },
  ]

  return (
    <>
      <PageHeader
        title="Requisitions"
        description="Raise manpower requisitions and track them through the approval chain to an open vacancy slot."
        actions={
          canManage && (
            <button type="button" className="btn-primary" onClick={openModal}>
              Raise requisition
            </button>
          )
        }
      />

      <Section>
        <DataTable
          rows={data?.items ?? []}
          columns={columns}
          rowKey={(row) => row.id}
          loading={loading}
          error={error}
          onRetry={reload}
          emptyTitle="No requisitions yet"
          emptyDescription="Raise a requisition to start the approval chain toward an open vacancy."
          page={page}
          size={size}
          total={data?.total}
          onPageChange={setPage}
        />
      </Section>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Raise requisition"
        description="Starts a requisition in RAISED status, awaiting manager then HR approval."
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" form="requisition-form" className="btn-primary" disabled={busy}>
              {busy ? 'Raising…' : 'Raise requisition'}
            </button>
          </>
        }
      >
        <form id="requisition-form" className="space-y-4" onSubmit={submitRequisition}>
          <Select
            label="Department"
            required
            placeholder="Select department"
            options={departmentOptions}
            value={form.department_id}
            onChange={(event) => setForm((current) => ({ ...current, department_id: event.target.value }))}
          />
          <TextInput
            label="Job title"
            required
            value={form.job_title}
            onChange={(event) => setForm((current) => ({ ...current, job_title: event.target.value }))}
          />
          <div className="grid grid-cols-2 gap-4">
            <TextInput
              label="Headcount"
              type="number"
              min={1}
              required
              value={form.headcount}
              onChange={(event) =>
                setForm((current) => ({ ...current, headcount: Number(event.target.value) || 1 }))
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
          <TextArea
            label="Justification"
            required
            value={form.justification}
            onChange={(event) => setForm((current) => ({ ...current, justification: event.target.value }))}
          />
          <div className="grid grid-cols-2 gap-4">
            <MoneyInput
              label="Budget minimum"
              valueCents={form.budget_min}
              onChangeCents={(cents) => setForm((current) => ({ ...current, budget_min: cents }))}
            />
            <MoneyInput
              label="Budget maximum"
              valueCents={form.budget_max}
              onChangeCents={(cents) => setForm((current) => ({ ...current, budget_max: cents }))}
            />
          </div>
          {formError && (
            <p role="alert" className="text-meta text-red-600">
              {formError}
            </p>
          )}
        </form>
      </Modal>

      <Modal
        open={rejectId !== null}
        onClose={() => setRejectId(null)}
        title="Reject requisition"
        description="Rejection is legal any time before the requisition reaches OPEN."
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setRejectId(null)} disabled={rejectBusy}>
              Cancel
            </button>
            <button type="submit" form="reject-form" className="btn-danger" disabled={rejectBusy}>
              {rejectBusy ? 'Rejecting…' : 'Reject requisition'}
            </button>
          </>
        }
      >
        <form id="reject-form" onSubmit={submitReject}>
          <FormField label="Reason" required>
            <textarea
              required
              rows={3}
              className="input resize-y"
              value={rejectReason}
              onChange={(event) => setRejectReason(event.target.value)}
            />
          </FormField>
        </form>
      </Modal>

      <p className="mt-2 text-micro text-stone-400">
        <Badge tone="neutral">Chain</Badge> RAISED → MANAGER_APPROVED → HR_APPROVED → OPEN. Only an
        OPEN requisition may spawn a vacancy.
      </p>
    </>
  )
}

import { useState } from 'react'
import type { FormEvent } from 'react'

import { Badge } from '@/components/Badge'
import type { Column } from '@/components/DataTable'
import { DataTable } from '@/components/DataTable'
import { Checkbox, TextArea, TextInput } from '@/components/FormField'
import { Modal } from '@/components/Modal'
import { PageHeader } from '@/components/PageHeader'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { formatNumber } from '@/lib/format'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'

interface PayrollGroup {
  id: number
  name: string
  code: string
  description: string | null
  pay_day_of_month: number
  is_active: boolean
  member_count: number
}

interface GroupFormState {
  name: string
  code: string
  description: string
  pay_day_of_month: string
  is_active: boolean
}

const EMPTY_FORM: GroupFormState = {
  name: '',
  code: '',
  description: '',
  pay_day_of_month: '25',
  is_active: true,
}

export default function PayrollGroups() {
  const toast = useToast()
  const { data, loading, error, reload } = useFetch<Page<PayrollGroup>>('/api/payroll/groups?size=200')
  const [run, busy] = useAction()

  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState<PayrollGroup | null>(null)
  const [form, setForm] = useState<GroupFormState>(EMPTY_FORM)
  const [formError, setFormError] = useState<string | null>(null)

  function openCreate() {
    setEditing(null)
    setForm(EMPTY_FORM)
    setFormError(null)
    setModalOpen(true)
  }

  function openEdit(group: PayrollGroup) {
    setEditing(group)
    setForm({
      name: group.name,
      code: group.code,
      description: group.description ?? '',
      pay_day_of_month: String(group.pay_day_of_month),
      is_active: group.is_active,
    })
    setFormError(null)
    setModalOpen(true)
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setFormError(null)

    const payDay = Number.parseInt(form.pay_day_of_month, 10)
    if (!form.name.trim() || !form.code.trim()) {
      setFormError('Name and code are required.')
      return
    }
    if (Number.isNaN(payDay) || payDay < 1 || payDay > 31) {
      setFormError('Pay day must be between 1 and 31.')
      return
    }

    try {
      if (editing) {
        await run(() =>
          api.patch(`/api/payroll/groups/${editing.id}`, {
            name: form.name.trim(),
            description: form.description.trim() || null,
            pay_day_of_month: payDay,
            is_active: form.is_active,
          }),
        )
        toast.success(`Payroll group ${form.name.trim()} updated`)
      } else {
        await run(() =>
          api.post('/api/payroll/groups', {
            name: form.name.trim(),
            code: form.code.trim(),
            description: form.description.trim() || null,
            pay_day_of_month: payDay,
            is_active: form.is_active,
          }),
        )
        toast.success(`Payroll group ${form.name.trim()} created`)
      }
      setModalOpen(false)
      reload()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  const columns: Column<PayrollGroup>[] = [
    {
      key: 'name',
      header: 'Group',
      sortValue: (row) => row.name,
      render: (row) => (
        <div>
          <p className="font-medium text-stone-800">{row.name}</p>
          {row.description && <p className="text-meta text-stone-500">{row.description}</p>}
        </div>
      ),
    },
    { key: 'code', header: 'Code', sortValue: (row) => row.code, render: (row) => row.code },
    {
      key: 'pay_day',
      header: 'Pay day',
      align: 'right',
      sortValue: (row) => row.pay_day_of_month,
      render: (row) => <span className="tabular">{row.pay_day_of_month}</span>,
    },
    {
      key: 'members',
      header: 'Members',
      align: 'right',
      sortValue: (row) => row.member_count,
      render: (row) => <span className="tabular">{formatNumber(row.member_count)}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      align: 'center',
      sortValue: (row) => (row.is_active ? 1 : 0),
      render: (row) =>
        row.is_active ? <Badge tone="success">Active</Badge> : <Badge tone="neutral">Inactive</Badge>,
    },
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (row) => (
        <button
          type="button"
          className="btn-ghost px-2 py-1"
          onClick={(event) => {
            event.stopPropagation()
            openEdit(row)
          }}
        >
          Edit
        </button>
      ),
    },
  ]

  return (
    <>
      <PageHeader
        title="Payroll groups"
        description="Pay-cycle groupings used to scope payroll runs, each with its own pay day of month."
        actions={
          <button type="button" className="btn-primary" onClick={openCreate}>
            New payroll group
          </button>
        }
      />

      <DataTable
        rows={data?.items ?? []}
        columns={columns}
        rowKey={(row) => row.id}
        loading={loading}
        error={error}
        onRetry={reload}
        onRowClick={openEdit}
        searchable
        searchPlaceholder="Search groups…"
        searchFields={(row) => `${row.name} ${row.code}`}
        emptyTitle="No payroll groups yet"
        emptyDescription="Create a payroll group to start running pay cycles for a set of employees."
        emptyAction={
          <button type="button" className="btn-primary" onClick={openCreate}>
            New payroll group
          </button>
        }
      />

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `Edit ${editing.name}` : 'New payroll group'}
        description={editing ? undefined : 'Payroll groups scope who is included in a payroll run.'}
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" form="payroll-group-form" className="btn-primary" disabled={busy}>
              {busy ? 'Saving…' : editing ? 'Save changes' : 'Create group'}
            </button>
          </>
        }
      >
        <form id="payroll-group-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
          <TextInput
            label="Group name"
            required
            value={form.name}
            onChange={(event) => setForm((state) => ({ ...state, name: event.target.value }))}
            maxLength={120}
          />
          <TextInput
            label="Code"
            required
            disabled={Boolean(editing)}
            hint={editing ? 'Code cannot be changed after creation.' : 'A short unique identifier, e.g. HQ-MTHLY.'}
            value={form.code}
            onChange={(event) => setForm((state) => ({ ...state, code: event.target.value.toUpperCase() }))}
            maxLength={16}
          />
          <TextArea
            label="Description"
            value={form.description}
            onChange={(event) => setForm((state) => ({ ...state, description: event.target.value }))}
          />
          <TextInput
            label="Pay day of month"
            type="number"
            min={1}
            max={31}
            required
            value={form.pay_day_of_month}
            onChange={(event) => setForm((state) => ({ ...state, pay_day_of_month: event.target.value }))}
          />
          <Checkbox
            label="Active"
            description="Inactive groups are kept for history but cannot start new payroll runs."
            checked={form.is_active}
            onChange={(checked) => setForm((state) => ({ ...state, is_active: checked }))}
          />
          {formError && (
            <p className="text-meta text-red-600" role="alert">
              {formError}
            </p>
          )}
        </form>
      </Modal>
    </>
  )
}

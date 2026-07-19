import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { StatusBadge } from '@/components/Badge'
import { Modal } from '@/components/Modal'
import { Checkbox, Select, TextArea, TextInput } from '@/components/FormField'
import { useToast } from '@/components/Toast'
import { api, withQuery } from '@/lib/api'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'
import { formatDate, formatMoney } from '@/lib/format'

type AssetStatus = 'AVAILABLE' | 'ISSUED' | 'RETIRED' | 'LOST'

interface AssetAssignment {
  id: number
  employee_id: number
  employee_name: string | null
  issued_at: string
  due_return_date: string | null
  returned_at: string | null
  condition_on_issue: string | null
  condition_on_return: string | null
}

interface Asset {
  id: number
  asset_tag: string
  name: string
  category: string
  serial_no: string | null
  purchase_date: string | null
  purchase_cost: number
  notes: string | null
  status: AssetStatus
  current_assignment: AssetAssignment | null
}

interface EmployeeOption {
  id: number
  full_name: string
  staff_no: string
}

function isOverdue(asset: Asset): boolean {
  const due = asset.current_assignment?.due_return_date
  if (!due || asset.status !== 'ISSUED') return false
  return new Date(due).getTime() < new Date().setHours(0, 0, 0, 0)
}

export default function Assets() {
  const toast = useToast()
  const [statusFilter, setStatusFilter] = useState('')
  const [overdueOnly, setOverdueOnly] = useState(false)

  const query = {
    status: statusFilter || undefined,
    overdue: overdueOnly || undefined,
    size: 200,
  }
  const {
    data,
    loading,
    error,
    reload,
  } = useFetch<Page<Asset>>(withQuery('/api/assets', query), [statusFilter, overdueOnly])
  const assets = useMemo(() => data?.items ?? [], [data])

  const { data: employeeData } = useFetch<Page<EmployeeOption>>('/api/employees?size=200')
  const employees = employeeData?.items ?? []

  const [issueTarget, setIssueTarget] = useState<Asset | null>(null)
  const [issueForm, setIssueForm] = useState({ employee_id: '', due_return_date: '', condition_on_issue: '' })
  const [issueError, setIssueError] = useState<string | null>(null)
  const [runIssue, issuing] = useAction()

  const [returnTarget, setReturnTarget] = useState<Asset | null>(null)
  const [returnCondition, setReturnCondition] = useState('')
  const [returnError, setReturnError] = useState<string | null>(null)
  const [runReturn, returning] = useAction()

  function openIssue(asset: Asset) {
    setIssueForm({ employee_id: '', due_return_date: '', condition_on_issue: '' })
    setIssueError(null)
    setIssueTarget(asset)
  }

  async function submitIssue(event: FormEvent) {
    event.preventDefault()
    if (!issueTarget) return
    setIssueError(null)
    try {
      await runIssue(() =>
        api.post(`/api/assets/${issueTarget.id}/issue`, {
          employee_id: Number(issueForm.employee_id),
          due_return_date: issueForm.due_return_date || null,
          condition_on_issue: issueForm.condition_on_issue || null,
        }),
      )
      toast.success(`${issueTarget.name} issued`)
      setIssueTarget(null)
      reload()
    } catch (caught) {
      setIssueError(errorMessage(caught))
    }
  }

  function openReturn(asset: Asset) {
    setReturnCondition('')
    setReturnError(null)
    setReturnTarget(asset)
  }

  async function submitReturn(event: FormEvent) {
    event.preventDefault()
    if (!returnTarget) return
    setReturnError(null)
    try {
      await runReturn(() =>
        api.post(`/api/assets/${returnTarget.id}/return`, {
          condition_on_return: returnCondition || null,
        }),
      )
      toast.success(`${returnTarget.name} returned`)
      setReturnTarget(null)
      reload()
    } catch (caught) {
      setReturnError(errorMessage(caught))
    }
  }

  const columns: Column<Asset>[] = [
    {
      key: 'tag',
      header: 'Tag',
      sortValue: (row) => row.asset_tag,
      render: (row) => <span className="tabular font-semibold text-stone-800">{row.asset_tag}</span>,
    },
    {
      key: 'name',
      header: 'Name',
      sortValue: (row) => row.name,
      render: (row) => (
        <div>
          <p className="font-medium text-stone-800">{row.name}</p>
          {row.serial_no && <p className="text-micro text-stone-500">S/N {row.serial_no}</p>}
        </div>
      ),
    },
    {
      key: 'category',
      header: 'Category',
      sortValue: (row) => row.category,
      render: (row) => row.category,
      hideOnMobile: true,
    },
    {
      key: 'status',
      header: 'Status',
      sortValue: (row) => row.status,
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: 'holder',
      header: 'Current holder',
      sortValue: (row) => row.current_assignment?.employee_name ?? '',
      render: (row) => row.current_assignment?.employee_name ?? <span className="text-stone-400">—</span>,
    },
    {
      key: 'cost',
      header: 'Purchase cost',
      align: 'right',
      sortValue: (row) => row.purchase_cost,
      render: (row) => <span className="tabular">{formatMoney(row.purchase_cost)}</span>,
      hideOnMobile: true,
    },
    {
      key: 'due',
      header: 'Due return',
      align: 'right',
      sortValue: (row) => row.current_assignment?.due_return_date ?? '',
      render: (row) =>
        row.current_assignment?.due_return_date ? (
          <span className={`tabular ${isOverdue(row) ? 'font-semibold text-red-600' : ''}`}>
            {formatDate(row.current_assignment.due_return_date)}
            {isOverdue(row) ? ' · Overdue' : ''}
          </span>
        ) : (
          <span className="text-stone-400">—</span>
        ),
    },
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (row) =>
        row.status === 'AVAILABLE' ? (
          <button
            type="button"
            className="btn-secondary px-2.5 py-1"
            onClick={(event) => {
              event.stopPropagation()
              openIssue(row)
            }}
          >
            Issue
          </button>
        ) : row.status === 'ISSUED' ? (
          <button
            type="button"
            className="btn-secondary px-2.5 py-1"
            onClick={(event) => {
              event.stopPropagation()
              openReturn(row)
            }}
          >
            Return
          </button>
        ) : null,
    },
  ]

  return (
    <>
      <PageHeader title="Assets" description="Company equipment register, issue and return tracking." />

      <Section>
        <DataTable
          rows={assets}
          columns={columns}
          rowKey={(row) => row.id}
          loading={loading}
          error={error}
          onRetry={reload}
          searchable
          searchPlaceholder="Search by tag or name…"
          searchFields={(row) => `${row.asset_tag} ${row.name} ${row.category}`}
          emptyTitle="No assets found"
          emptyDescription="Try clearing the filters below."
          toolbar={
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Filter by status"
                className="input py-1.5 text-meta"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
              >
                <option value="">All statuses</option>
                <option value="AVAILABLE">Available</option>
                <option value="ISSUED">Issued</option>
                <option value="RETIRED">Retired</option>
                <option value="LOST">Lost</option>
              </select>
              <Checkbox label="Overdue returns only" checked={overdueOnly} onChange={setOverdueOnly} />
            </div>
          }
        />
      </Section>

      <Modal
        open={issueTarget !== null}
        onClose={() => setIssueTarget(null)}
        title={issueTarget ? `Issue ${issueTarget.name}` : 'Issue asset'}
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setIssueTarget(null)} disabled={issuing}>
              Cancel
            </button>
            <button type="submit" form="issue-asset-form" className="btn-primary" disabled={issuing}>
              {issuing ? 'Issuing…' : 'Issue asset'}
            </button>
          </>
        }
      >
        <form id="issue-asset-form" className="flex flex-col gap-4" onSubmit={submitIssue}>
          {issueError && (
            <p className="rounded-lg bg-red-50 px-3 py-2 text-meta text-red-700" role="alert">
              {issueError}
            </p>
          )}
          <Select
            label="Employee"
            required
            placeholder="Select an employee"
            options={employees.map((employee) => ({
              value: employee.id,
              label: `${employee.full_name} (${employee.staff_no})`,
            }))}
            value={issueForm.employee_id}
            onChange={(event) => setIssueForm((current) => ({ ...current, employee_id: event.target.value }))}
          />
          <TextInput
            label="Due return date"
            type="date"
            value={issueForm.due_return_date}
            onChange={(event) => setIssueForm((current) => ({ ...current, due_return_date: event.target.value }))}
          />
          <TextArea
            label="Condition on issue"
            rows={2}
            value={issueForm.condition_on_issue}
            onChange={(event) =>
              setIssueForm((current) => ({ ...current, condition_on_issue: event.target.value }))
            }
          />
        </form>
      </Modal>

      <Modal
        open={returnTarget !== null}
        onClose={() => setReturnTarget(null)}
        title={returnTarget ? `Return ${returnTarget.name}` : 'Return asset'}
        description={
          returnTarget?.current_assignment?.employee_name
            ? `Currently held by ${returnTarget.current_assignment.employee_name}`
            : undefined
        }
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setReturnTarget(null)} disabled={returning}>
              Cancel
            </button>
            <button type="submit" form="return-asset-form" className="btn-primary" disabled={returning}>
              {returning ? 'Recording…' : 'Return asset'}
            </button>
          </>
        }
      >
        <form id="return-asset-form" className="flex flex-col gap-4" onSubmit={submitReturn}>
          {returnError && (
            <p className="rounded-lg bg-red-50 px-3 py-2 text-meta text-red-700" role="alert">
              {returnError}
            </p>
          )}
          <TextArea
            label="Condition on return"
            rows={3}
            value={returnCondition}
            onChange={(event) => setReturnCondition(event.target.value)}
          />
        </form>
      </Modal>
    </>
  )
}

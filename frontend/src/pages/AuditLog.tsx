import { useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { Badge } from '@/components/Badge'
import { Modal } from '@/components/Modal'
import { useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'
import { formatDateTime } from '@/lib/format'

interface AuditLogRow {
  id: number
  actor_id: number | null
  actor_email: string | null
  action: string
  entity: string
  entity_id: number | null
  before: string | null
  after: string | null
  ip_address: string | null
  created_at: string
}

const SIZE = 25

const ACTIONS: { value: string; label: string }[] = [
  { value: 'CREATE', label: 'Create' },
  { value: 'UPDATE', label: 'Update' },
  { value: 'DELETE', label: 'Delete' },
  { value: 'ACTIVATE', label: 'Activate' },
  { value: 'DEACTIVATE', label: 'Deactivate' },
  { value: 'RESET_PASSWORD', label: 'Reset password' },
  { value: 'EVALUATE', label: 'Evaluate' },
]

const ENTITIES: { value: string; label: string }[] = [
  { value: 'User', label: 'User' },
  { value: 'AlertRule', label: 'Alert rule' },
  { value: 'Employee', label: 'Employee' },
]

function actionTone(action: string): 'neutral' | 'success' | 'warning' | 'danger' | 'info' {
  switch (action) {
    case 'CREATE':
    case 'ACTIVATE':
      return 'success'
    case 'UPDATE':
      return 'info'
    case 'DELETE':
    case 'DEACTIVATE':
      return 'danger'
    case 'RESET_PASSWORD':
      return 'warning'
    default:
      return 'neutral'
  }
}

export default function AuditLog() {
  const [page, setPage] = useState(1)
  const [actor, setActor] = useState('')
  const [action, setAction] = useState('')
  const [entity, setEntity] = useState('')
  const [fromDate, setFromDate] = useState('')
  const [toDate, setToDate] = useState('')
  const [selected, setSelected] = useState<AuditLogRow | null>(null)

  const query = new URLSearchParams()
  query.set('page', String(page))
  query.set('size', String(SIZE))
  if (actor.trim()) query.set('actor', actor.trim())
  if (action) query.set('action', action)
  if (entity) query.set('entity', entity)
  if (fromDate) query.set('date_from', fromDate)
  if (toDate) query.set('date_to', toDate)

  const { data, loading, error, reload } = useFetch<Page<AuditLogRow>>(
    `/api/admin/audit-log?${query.toString()}`,
    [page, actor, action, entity, fromDate, toDate],
  )

  function updateFilter(setter: (value: string) => void) {
    return (value: string) => {
      setPage(1)
      setter(value)
    }
  }

  const columns: Column<AuditLogRow>[] = [
    {
      key: 'when',
      header: 'When',
      sortValue: (row) => row.created_at,
      render: (row) => <span className="tabular">{formatDateTime(row.created_at)}</span>,
    },
    {
      key: 'actor',
      header: 'Actor',
      sortValue: (row) => row.actor_email ?? '',
      render: (row) => row.actor_email ?? <span className="text-stone-400">System</span>,
    },
    {
      key: 'action',
      header: 'Action',
      sortValue: (row) => row.action,
      render: (row) => <Badge tone={actionTone(row.action)}>{row.action}</Badge>,
    },
    {
      key: 'entity',
      header: 'Entity',
      sortValue: (row) => row.entity,
      render: (row) => (
        <span className="text-body text-stone-700">
          {row.entity}
          {row.entity_id !== null ? ` #${row.entity_id}` : ''}
        </span>
      ),
    },
    {
      key: 'ip',
      header: 'IP address',
      sortValue: (row) => row.ip_address ?? '',
      render: (row) => <span className="tabular">{row.ip_address ?? '—'}</span>,
      hideOnMobile: true,
    },
  ]

  return (
    <>
      <PageHeader
        title="Audit log"
        description="A tamper-evident record of account and data changes."
      />

      <DataTable
        rows={data?.items ?? []}
        columns={columns}
        rowKey={(row) => row.id}
        loading={loading}
        error={error}
        onRetry={reload}
        onRowClick={(row) => setSelected(row)}
        emptyTitle="No audit entries"
        emptyDescription="Try adjusting your filters."
        page={data?.page ?? page}
        size={data?.size ?? SIZE}
        total={data?.total ?? 0}
        onPageChange={setPage}
        toolbar={
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[12rem] flex-1">
              <input
                type="search"
                value={actor}
                onChange={(event) => updateFilter(setActor)(event.target.value)}
                placeholder="Search actor email…"
                aria-label="Search actor email"
                className="input py-1.5 text-meta"
              />
            </div>
            <select
              value={action}
              onChange={(event) => updateFilter(setAction)(event.target.value)}
              aria-label="Filter by action"
              className="input w-auto py-1.5 text-meta"
            >
              <option value="">All actions</option>
              {ACTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <select
              value={entity}
              onChange={(event) => updateFilter(setEntity)(event.target.value)}
              aria-label="Filter by entity"
              className="input w-auto py-1.5 text-meta"
            >
              <option value="">All entities</option>
              {ENTITIES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <input
              type="date"
              value={fromDate}
              onChange={(event) => updateFilter(setFromDate)(event.target.value)}
              aria-label="From date"
              className="input w-auto py-1.5 text-meta"
            />
            <input
              type="date"
              value={toDate}
              onChange={(event) => updateFilter(setToDate)(event.target.value)}
              aria-label="To date"
              className="input w-auto py-1.5 text-meta"
            />
          </div>
        }
      />

      <Modal
        open={!!selected}
        onClose={() => setSelected(null)}
        title="Audit entry detail"
        size="lg"
      >
        {selected && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-4 text-meta">
              <div>
                <p className="text-stone-500">Action</p>
                <Badge tone={actionTone(selected.action)}>{selected.action}</Badge>
              </div>
              <div>
                <p className="text-stone-500">Entity</p>
                <p className="text-stone-800">
                  {selected.entity} #{selected.entity_id ?? '—'}
                </p>
              </div>
              <div>
                <p className="text-stone-500">Actor</p>
                <p className="text-stone-800">{selected.actor_email ?? 'System'}</p>
              </div>
              <div>
                <p className="text-stone-500">Timestamp</p>
                <p className="text-stone-800">{formatDateTime(selected.created_at)}</p>
              </div>
              {selected.ip_address && (
                <div>
                  <p className="text-stone-500">IP address</p>
                  <p className="text-stone-800">{selected.ip_address}</p>
                </div>
              )}
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <div className="rounded-card border border-stone-200 bg-stone-50/60 p-3">
                <p className="mb-2 text-meta font-semibold text-stone-700">Before</p>
                {selected.before ? (
                  <pre className="overflow-x-auto whitespace-pre-wrap text-micro text-stone-600">
                    {selected.before}
                  </pre>
                ) : (
                  <p className="text-meta text-stone-400">No prior snapshot</p>
                )}
              </div>
              <div className="rounded-card border border-stone-200 bg-stone-50/60 p-3">
                <p className="mb-2 text-meta font-semibold text-stone-700">After</p>
                {selected.after ? (
                  <pre className="overflow-x-auto whitespace-pre-wrap text-micro text-stone-600">
                    {selected.after}
                  </pre>
                ) : (
                  <p className="text-meta text-stone-400">No after snapshot</p>
                )}
              </div>
            </div>
          </div>
        )}
      </Modal>
    </>
  )
}

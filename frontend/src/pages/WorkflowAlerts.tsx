import { useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { Badge, StatusBadge } from '@/components/Badge'
import { Modal, ConfirmDialog } from '@/components/Modal'
import { TextInput, Select } from '@/components/FormField'
import { Tabs } from '@/components/Tabs'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import type { Page } from '@/lib/api'
import { useFetch, useAction, errorMessage } from '@/lib/useApi'
import { formatDate, formatDateTime, humanise } from '@/lib/format'

interface AlertRule {
  id: number
  name: string
  trigger_type: string
  lead_days: number
  recipient_roles: string
  is_active: boolean
  description: string | null
}

interface NotificationRow {
  id: number
  alert_rule_id: number | null
  recipient_role: string | null
  recipient_employee_id: number | null
  entity_type: string
  entity_id: number
  title: string
  message: string
  severity: string
  due_date: string | null
  is_read: boolean
  created_at: string
}

interface WorkflowSummary {
  unread_notifications: number
  overdue_items: number
  due_soon_items: number
  active_rules: number
}

const TABS = [
  { key: 'rules', label: 'Alert rules' },
  { key: 'notifications', label: 'Notifications' },
]

const TRIGGER_TYPES: { value: string; label: string }[] = [
  { value: 'PROBATION_CONFIRMATION', label: 'Probation confirmation' },
  { value: 'CONTRACT_EXPIRY', label: 'Contract expiry' },
  { value: 'WORK_PASS_EXPIRY', label: 'Work pass expiry' },
  { value: 'CERTIFICATION_RENEWAL', label: 'Certification renewal' },
]

const RECIPIENT_OPTIONS: { value: string; label: string }[] = [
  { value: 'HR_MANAGER', label: 'HR Manager' },
  { value: 'HR_EXEC', label: 'HR Executive' },
  { value: 'ADMIN', label: 'Admin' },
  { value: 'MANAGER', label: 'Manager' },
  { value: 'PAYROLL_OFFICER', label: 'Payroll Officer' },
]

const SIZE = 25

function severityTone(severity: string): 'neutral' | 'success' | 'warning' | 'danger' | 'info' {
  switch (severity) {
    case 'OVERDUE':
      return 'danger'
    case 'DUE_SOON':
      return 'warning'
    case 'INFO':
      return 'info'
    default:
      return 'neutral'
  }
}

export default function WorkflowAlerts() {
  const toast = useToast()
  const [activeTab, setActiveTab] = useState('rules')
  const [page, setPage] = useState(1)
  const [readFilter, setReadFilter] = useState('')

  const [createOpen, setCreateOpen] = useState(false)
  const [form, setForm] = useState({
    name: '',
    trigger_type: 'PROBATION_CONFIRMATION',
    lead_days: 30,
    recipient_roles: ['HR_MANAGER'],
    description: '',
  })
  const [formError, setFormError] = useState<string | null>(null)
  const [runAction, busy] = useAction()

  const [deleteRule, setDeleteRule] = useState<AlertRule | null>(null)

  const {
    data: rules,
    loading: rulesLoading,
    error: rulesError,
    reload: reloadRules,
  } = useFetch<AlertRule[]>('/api/workflow/rules')

  const query = new URLSearchParams()
  query.set('page', String(page))
  query.set('size', String(SIZE))
  if (readFilter) query.set('is_read', readFilter)

  const {
    data: notificationPage,
    loading: notificationsLoading,
    error: notificationsError,
    reload: reloadNotifications,
  } = useFetch<Page<NotificationRow>>(`/api/workflow/notifications?${query.toString()}`, [
    page,
    readFilter,
  ])

  const { data: summary, reload: reloadSummary } = useFetch<WorkflowSummary>('/api/workflow/summary')

  async function createRule() {
    setFormError(null)
    if (!form.name.trim()) {
      setFormError('Rule name is required.')
      return
    }
    try {
      await runAction(() =>
        api.post('/api/workflow/rules', {
          name: form.name.trim(),
          trigger_type: form.trigger_type,
          lead_days: Number(form.lead_days),
          recipient_roles: form.recipient_roles.join(','),
          description: form.description.trim() || null,
        }),
      )
      setCreateOpen(false)
      setForm({
        name: '',
        trigger_type: 'PROBATION_CONFIRMATION',
        lead_days: 30,
        recipient_roles: ['HR_MANAGER'],
        description: '',
      })
      toast.success('Alert rule created.')
      reloadRules()
      reloadSummary()
    } catch (caught) {
      const message = errorMessage(caught)
      setFormError(message)
      toast.error(message)
    }
  }

  async function removeRule() {
    if (!deleteRule) return
    try {
      await runAction(() => api.delete(`/api/workflow/rules/${deleteRule.id}`))
      toast.success('Alert rule deleted.')
      setDeleteRule(null)
      reloadRules()
      reloadSummary()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  async function runEvaluate() {
    try {
      const result = await runAction(() =>
        api.post<{ created: number }>('/api/workflow/evaluate', {}),
      )
      toast.success(`Evaluation complete — ${result.created} notification${result.created === 1 ? '' : 's'} created.`)
      reloadNotifications()
      reloadSummary()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  async function markRead(id: number) {
    try {
      await runAction(() => api.post(`/api/workflow/notifications/${id}/read`, {}))
      toast.success('Marked as read.')
      reloadNotifications()
      reloadSummary()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  const ruleColumns: Column<AlertRule>[] = [
    {
      key: 'name',
      header: 'Rule',
      sortValue: (row) => row.name,
      render: (row) => (
        <div className="min-w-0">
          <p className="text-body font-medium text-stone-800">{row.name}</p>
          {row.description && (
            <p className="text-micro text-stone-500">{row.description}</p>
          )}
        </div>
      ),
    },
    {
      key: 'trigger',
      header: 'Trigger',
      sortValue: (row) => row.trigger_type,
      render: (row) => <Badge tone="info">{humanise(row.trigger_type)}</Badge>,
    },
    {
      key: 'lead',
      header: 'Lead days',
      sortValue: (row) => row.lead_days,
      render: (row) => <span className="tabular">{row.lead_days}</span>,
      align: 'right',
    },
    {
      key: 'recipients',
      header: 'Recipients',
      render: (row) => (
        <span className="text-meta text-stone-600">
          {row.recipient_roles
            .split(',')
            .map((role) => humanise(role.trim()))
            .join(', ')}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      sortValue: (row) => (row.is_active ? 'Active' : 'Inactive'),
      render: (row) => <StatusBadge status={row.is_active ? 'ACTIVE' : 'INACTIVE'} />,
    },
    {
      key: 'actions',
      header: '',
      render: (row) => (
        <button
          type="button"
          className="text-meta font-semibold text-red-600 hover:text-red-700"
          onClick={() => setDeleteRule(row)}
        >
          Delete
        </button>
      ),
    },
  ]

  const notificationColumns: Column<NotificationRow>[] = [
    {
      key: 'title',
      header: 'Notification',
      sortValue: (row) => row.title,
      render: (row) => (
        <div className="min-w-0">
          <p className={`text-body font-medium ${row.is_read ? 'text-stone-500' : 'text-stone-800'}`}>
            {row.title}
          </p>
          <p className="text-micro text-stone-500">{row.message}</p>
        </div>
      ),
    },
    {
      key: 'severity',
      header: 'Severity',
      sortValue: (row) => row.severity,
      render: (row) => <Badge tone={severityTone(row.severity)}>{humanise(row.severity)}</Badge>,
    },
    {
      key: 'due',
      header: 'Due',
      sortValue: (row) => row.due_date ?? '',
      render: (row) => <span className="tabular">{row.due_date ? formatDate(row.due_date) : '—'}</span>,
    },
    {
      key: 'created',
      header: 'Raised',
      sortValue: (row) => row.created_at,
      render: (row) => <span className="tabular">{formatDateTime(row.created_at)}</span>,
      hideOnMobile: true,
    },
    {
      key: 'actions',
      header: '',
      render: (row) => (
        <button
          type="button"
          className="text-meta font-semibold text-brand-700 hover:text-brand-800 disabled:text-stone-400"
          onClick={() => void markRead(row.id)}
          disabled={row.is_read}
        >
          {row.is_read ? 'Read' : 'Mark read'}
        </button>
      ),
    },
  ]

  return (
    <>
      <PageHeader
        title="Workflow alerts"
        description="Automated alerts for probation confirmations, contract and pass expiries, and certification renewals."
        actions={
          <>
            <button type="button" className="btn-secondary" onClick={() => void runEvaluate()}>
              Run now
            </button>
            <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}>
              New rule
            </button>
          </>
        }
      />

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="card p-4">
          <p className="text-meta text-stone-500">Unread notifications</p>
          <p className="mt-1 text-2xl font-semibold text-stone-900">
            {summary?.unread_notifications ?? '—'}
          </p>
        </div>
        <div className="card p-4">
          <p className="text-meta text-stone-500">Overdue</p>
          <p className="mt-1 text-2xl font-semibold text-red-600">{summary?.overdue_items ?? '—'}</p>
        </div>
        <div className="card p-4">
          <p className="text-meta text-stone-500">Due soon</p>
          <p className="mt-1 text-2xl font-semibold text-amber-600">{summary?.due_soon_items ?? '—'}</p>
        </div>
        <div className="card p-4">
          <p className="text-meta text-stone-500">Active rules</p>
          <p className="mt-1 text-2xl font-semibold text-stone-900">{summary?.active_rules ?? '—'}</p>
        </div>
      </div>

      <div className="card overflow-hidden">
        <Tabs tabs={TABS} active={activeTab} onChange={setActiveTab} />
        <div className="p-4">
          {activeTab === 'rules' && (
            <DataTable
              rows={rules ?? []}
              columns={ruleColumns}
              rowKey={(row) => row.id}
              loading={rulesLoading}
              error={rulesError}
              onRetry={reloadRules}
              emptyTitle="No alert rules"
              emptyDescription="Create a rule to start raising workflow alerts."
            />
          )}

          {activeTab === 'notifications' && (
            <DataTable
              rows={notificationPage?.items ?? []}
              columns={notificationColumns}
              rowKey={(row) => row.id}
              loading={notificationsLoading}
              error={notificationsError}
              onRetry={reloadNotifications}
              emptyTitle="No notifications"
              emptyDescription="Run the alert sweep to generate notifications."
              page={notificationPage?.page ?? page}
              size={notificationPage?.size ?? SIZE}
              total={notificationPage?.total ?? 0}
              onPageChange={setPage}
              toolbar={
                <select
                  value={readFilter}
                  onChange={(event) => {
                    setPage(1)
                    setReadFilter(event.target.value)
                  }}
                  aria-label="Filter by read state"
                  className="input w-auto py-1.5 text-meta"
                >
                  <option value="">All notifications</option>
                  <option value="false">Unread</option>
                  <option value="true">Read</option>
                </select>
              }
            />
          )}
        </div>
      </div>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New alert rule"
        description="Raise notifications before a dated event occurs."
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setCreateOpen(false)}
              disabled={busy}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={createRule}
              disabled={busy}
            >
              {busy ? 'Creating…' : 'Create rule'}
            </button>
          </>
        }
      >
        <div className="space-y-4">
          {formError && (
            <p role="alert" className="text-meta text-red-600">
              {formError}
            </p>
          )}
          <TextInput
            label="Rule name"
            required
            value={form.name}
            onChange={(event) => setForm((f) => ({ ...f, name: event.target.value }))}
          />
          <Select
            label="Trigger"
            value={form.trigger_type}
            onChange={(event) => setForm((f) => ({ ...f, trigger_type: event.target.value }))}
            options={TRIGGER_TYPES}
          />
          <TextInput
            label="Lead days"
            type="number"
            min={0}
            value={form.lead_days}
            onChange={(event) => setForm((f) => ({ ...f, lead_days: Number(event.target.value) }))}
            hint="How many days before the event to raise the alert. 0 means on the day."
          />
          <div>
            <p className="mb-1.5 text-meta font-semibold text-stone-700">Recipients</p>
            <div className="space-y-2 rounded-card border border-stone-200 p-2">
              {RECIPIENT_OPTIONS.map((option) => (
                <label
                  key={option.value}
                  className="flex items-center gap-2 text-meta text-stone-700"
                >
                  <input
                    type="checkbox"
                    checked={form.recipient_roles.includes(option.value)}
                    onChange={(event) => {
                      setForm((f) => ({
                        ...f,
                        recipient_roles: event.target.checked
                          ? [...f.recipient_roles, option.value]
                          : f.recipient_roles.filter((role) => role !== option.value),
                      }))
                    }}
                    className="h-4 w-4 rounded border-stone-300 text-brand-500 focus:ring-brand-500/40"
                  />
                  {option.label}
                </label>
              ))}
            </div>
          </div>
          <TextInput
            label="Description"
            value={form.description}
            onChange={(event) => setForm((f) => ({ ...f, description: event.target.value }))}
          />
        </div>
      </Modal>

      <ConfirmDialog
        open={!!deleteRule}
        onClose={() => setDeleteRule(null)}
        onConfirm={removeRule}
        title="Delete alert rule"
        message={`Delete "${deleteRule?.name ?? ''}"? This will stop new notifications from this rule.`}
        confirmLabel="Delete"
        tone="danger"
        busy={busy}
      />
    </>
  )
}

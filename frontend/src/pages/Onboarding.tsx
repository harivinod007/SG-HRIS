import { useMemo, useState } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { StatusBadge } from '@/components/Badge'
import { DataState, EmptyState } from '@/components/States'
import { SegmentedControl } from '@/components/Tabs'
import { useToast } from '@/components/Toast'
import { HR_ROLES, useAuth } from '@/lib/auth'
import { api } from '@/lib/api'
import { errorMessage, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'
import { formatDate, formatDateTime } from '@/lib/format'

type TaskStatus = 'PENDING' | 'IN_PROGRESS' | 'DONE' | 'BLOCKED'
type OwningDepartment = 'IT' | 'HR' | 'FINANCE' | 'FACILITIES' | 'MANAGER'

const DEPARTMENT_ORDER: OwningDepartment[] = ['IT', 'HR', 'FINANCE', 'FACILITIES', 'MANAGER']
const TASK_STATUS_OPTIONS: TaskStatus[] = ['PENDING', 'IN_PROGRESS', 'DONE', 'BLOCKED']

interface LifecycleTask {
  id: number
  lifecycle_case_id: number
  title: string
  description: string | null
  owning_department: OwningDepartment
  assignee_id: number | null
  due_date: string | null
  status: TaskStatus
  completed_at: string | null
  sort_order: number
}

interface LifecycleCase {
  id: number
  employee_id: number
  employee_name: string | null
  case_type: 'ONBOARDING' | 'OFFBOARDING'
  status: 'OPEN' | 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED'
  start_date: string
  target_date: string | null
  completed_at: string | null
  notes: string | null
  task_count: number
  is_empty: boolean
  tasks: LifecycleTask[]
}

interface Notification {
  id: number
  entity_type: string
  entity_id: number
  title: string
  message: string
  severity: string
  recipient_role: string | null
  created_at: string
}

function isOverdue(task: LifecycleTask): boolean {
  if (!task.due_date || task.status === 'DONE') return false
  return new Date(task.due_date).getTime() < new Date().setHours(0, 0, 0, 0)
}

export default function Onboarding() {
  const toast = useToast()
  const { hasRole } = useAuth()
  const isHR = hasRole(...HR_ROLES)

  const [statusFilter, setStatusFilter] = useState<'active' | 'all'> ('active')
  const [selectedCaseId, setSelectedCaseId] = useState<number | null>(null)

  const {
    data: caseData,
    loading: casesLoading,
    error: casesError,
    reload: reloadCases,
  } = useFetch<Page<LifecycleCase>>('/api/lifecycle/cases?case_type=ONBOARDING&size=200')

  const cases = useMemo(() => caseData?.items ?? [], [caseData])
  const visibleCases = useMemo(
    () =>
      statusFilter === 'all'
        ? cases
        : cases.filter((c) => c.status === 'OPEN' || c.status === 'IN_PROGRESS'),
    [cases, statusFilter],
  )

  const {
    data: selectedCase,
    loading: caseLoading,
    error: caseError,
    reload: reloadCase,
  } = useFetch<LifecycleCase>(selectedCaseId ? `/api/lifecycle/cases/${selectedCaseId}` : null, [selectedCaseId])

  const notificationsPath = isHR && selectedCaseId ? '/api/workflow/notifications?size=200' : null
  const { data: notificationPage, loading: notificationsLoading } = useFetch<Page<Notification>>(
    notificationsPath,
    [selectedCaseId],
  )
  const trace = (notificationPage?.items ?? []).filter(
    (n) => n.entity_type === 'LifecycleCase' && n.entity_id === selectedCaseId,
  )

  async function updateTaskStatus(taskId: number, status: TaskStatus) {
    try {
      await api.patch(`/api/lifecycle/tasks/${taskId}`, { status })
      toast.success('Task updated')
      reloadCase()
      reloadCases()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  function progressOf(lifecycleCase: LifecycleCase): { done: number; total: number } {
    const total = lifecycleCase.task_count
    const done = lifecycleCase.tasks.filter((task) => task.status === 'DONE').length
    return { done, total }
  }

  const grouped = useMemo(() => {
    const map = new Map<OwningDepartment, LifecycleTask[]>()
    for (const department of DEPARTMENT_ORDER) map.set(department, [])
    for (const task of selectedCase?.tasks ?? []) {
      const bucket = map.get(task.owning_department)
      if (bucket) bucket.push(task)
      else map.set(task.owning_department, [task])
    }
    return map
  }, [selectedCase])

  return (
    <>
      <PageHeader
        title="Onboarding"
        description="New-hire checklists across IT, HR, Finance, Facilities and the hiring manager."
        actions={
          <SegmentedControl
            options={[
              { value: 'active', label: 'Active' },
              { value: 'all', label: 'All' },
            ]}
            value={statusFilter}
            onChange={(value) => setStatusFilter(value as 'active' | 'all')}
          />
        }
      />

      <div className="flex flex-col gap-6 lg:flex-row">
        <div className="lg:w-80 lg:shrink-0">
          <DataState
            loading={casesLoading}
            error={casesError}
            onRetry={reloadCases}
            isEmpty={visibleCases.length === 0}
            emptyTitle="No onboarding cases"
            emptyDescription="Cases open automatically when a new employee is created."
          >
            <div className="flex flex-col gap-2.5">
              {visibleCases.map((lifecycleCase) => {
                const { done, total } = progressOf(lifecycleCase)
                const overdueCount = lifecycleCase.tasks.filter(isOverdue).length
                return (
                  <button
                    key={lifecycleCase.id}
                    type="button"
                    onClick={() => setSelectedCaseId(lifecycleCase.id)}
                    className={`card flex flex-col gap-2 p-3.5 text-left transition-colors hover:border-stone-300 ${
                      selectedCaseId === lifecycleCase.id ? 'ring-2 ring-brand-500/50' : ''
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="min-w-0 truncate font-medium text-stone-800">
                        {lifecycleCase.employee_name ?? `Employee #${lifecycleCase.employee_id}`}
                      </p>
                      <StatusBadge status={lifecycleCase.status} />
                    </div>
                    <p className="text-meta text-stone-500">
                      Target: {lifecycleCase.target_date ? formatDate(lifecycleCase.target_date) : '—'}
                    </p>
                    <div className="h-1.5 overflow-hidden rounded-full bg-stone-100">
                      <div
                        className="h-full rounded-full bg-brand-500"
                        style={{ width: `${total > 0 ? Math.round((done / total) * 100) : 0}%` }}
                      />
                    </div>
                    <div className="flex items-center justify-between text-micro text-stone-500">
                      <span className="tabular">{done} / {total} tasks</span>
                      {overdueCount > 0 && <span className="font-semibold text-red-600">{overdueCount} overdue</span>}
                    </div>
                  </button>
                )
              })}
            </div>
          </DataState>
        </div>

        <div className="min-w-0 flex-1">
          {!selectedCaseId ? (
            <div className="card p-6">
              <EmptyState title="Select a case" description="Choose an onboarding case on the left to see its checklist." />
            </div>
          ) : (
            <DataState
              loading={caseLoading}
              error={caseError}
              onRetry={reloadCase}
              isEmpty={!caseLoading && !caseError && !selectedCase}
              emptyTitle="Case not found"
            >
              {selectedCase && (
                <>
                  <div className="card mb-4 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <p className="text-heading text-stone-900">
                          {selectedCase.employee_name ?? `Employee #${selectedCase.employee_id}`}
                        </p>
                        <p className="text-meta text-stone-500">
                          Started {formatDate(selectedCase.start_date)}
                          {selectedCase.target_date ? ` · Target ${formatDate(selectedCase.target_date)}` : ''}
                        </p>
                      </div>
                      <StatusBadge status={selectedCase.status} />
                    </div>
                    {selectedCase.is_empty && (
                      <p className="mt-2 text-meta text-amber-700">
                        This case has no checklist items — no active onboarding template was configured when it opened.
                      </p>
                    )}
                  </div>

                  {isHR && (
                    <Section title="Automation trace" description="Notifications raised automatically for this case.">
                      <div className="card">
                        {notificationsLoading ? (
                          <p className="px-4 py-3 text-meta text-stone-500">Loading notifications…</p>
                        ) : trace.length === 0 ? (
                          <div className="p-6">
                            <EmptyState
                              title="No notifications raised"
                              description="Nothing has been raised automatically for this case yet."
                            />
                          </div>
                        ) : (
                          <div className="divide-y divide-stone-100">
                            {trace.map((notification) => (
                              <div key={notification.id} className="px-4 py-3">
                                <div className="flex items-center justify-between gap-2">
                                  <p className="font-medium text-stone-800">{notification.title}</p>
                                  <span className="tabular text-micro text-stone-400">
                                    {formatDateTime(notification.created_at)}
                                  </span>
                                </div>
                                <p className="text-meta text-stone-600">{notification.message}</p>
                                {notification.recipient_role && (
                                  <p className="mt-0.5 text-micro uppercase text-stone-400">
                                    To: {notification.recipient_role}
                                  </p>
                                )}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </Section>
                  )}

                  <Section title="Checklist">
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
                      {DEPARTMENT_ORDER.filter((department) => (grouped.get(department) ?? []).length > 0).map(
                        (department) => (
                          <div key={department} className="card p-3.5">
                            <p className="label-micro mb-2.5">{department}</p>
                            <div className="flex flex-col gap-2.5">
                              {(grouped.get(department) ?? []).map((task) => {
                                const overdue = isOverdue(task)
                                return (
                                  <div
                                    key={task.id}
                                    className={`rounded-lg border px-3 py-2.5 ${
                                      overdue ? 'border-red-200 bg-red-50' : 'border-stone-200 bg-stone-50/60'
                                    }`}
                                  >
                                    <p className="text-meta font-medium text-stone-800">{task.title}</p>
                                    <div className="mt-1 flex items-center justify-between gap-2">
                                      <span
                                        className={`tabular text-micro ${
                                          overdue ? 'font-semibold text-red-600' : 'text-stone-500'
                                        }`}
                                      >
                                        {task.due_date ? `Due ${formatDate(task.due_date)}` : 'No due date'}
                                        {overdue ? ' · Overdue' : ''}
                                      </span>
                                    </div>
                                    <select
                                      aria-label={`Status for ${task.title}`}
                                      value={task.status}
                                      onChange={(event) =>
                                        updateTaskStatus(task.id, event.target.value as TaskStatus)
                                      }
                                      className="input mt-2 py-1 text-meta"
                                    >
                                      {TASK_STATUS_OPTIONS.map((status) => (
                                        <option key={status} value={status}>
                                          {status.replace('_', ' ')}
                                        </option>
                                      ))}
                                    </select>
                                  </div>
                                )
                              })}
                            </div>
                          </div>
                        ),
                      )}
                    </div>
                  </Section>
                </>
              )}
            </DataState>
          )}
        </div>
      </div>
    </>
  )
}

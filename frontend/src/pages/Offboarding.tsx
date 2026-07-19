import { useMemo, useState } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { StatusBadge } from '@/components/Badge'
import { DataState, EmptyState } from '@/components/States'
import { SegmentedControl } from '@/components/Tabs'
import { ConfirmDialog } from '@/components/Modal'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'
import { formatDate } from '@/lib/format'

interface LifecycleTask {
  id: number
  title: string
  owning_department: string
  due_date: string | null
  status: string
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

interface ClearanceDepartmentStatus {
  department: string
  total: number
  cleared: number
  pending: number
  is_clear: boolean
}

interface Clearance {
  case_id: number
  case_status: string
  is_clear: boolean
  departments: ClearanceDepartmentStatus[]
  outstanding_items: string[]
}

export default function Offboarding() {
  const toast = useToast()
  const [statusFilter, setStatusFilter] = useState<'active' | 'all'>('active')
  const [selectedCaseId, setSelectedCaseId] = useState<number | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)

  const {
    data: caseData,
    loading: casesLoading,
    error: casesError,
    reload: reloadCases,
  } = useFetch<Page<LifecycleCase>>('/api/lifecycle/cases?case_type=OFFBOARDING&size=200')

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

  const {
    data: clearance,
    loading: clearanceLoading,
    error: clearanceError,
    reload: reloadClearance,
  } = useFetch<Clearance>(selectedCaseId ? `/api/lifecycle/cases/${selectedCaseId}/clearance` : null, [
    selectedCaseId,
  ])

  const [runClose, closing] = useAction()

  async function closeCase() {
    if (!selectedCaseId) return
    try {
      await runClose(() => api.post(`/api/lifecycle/cases/${selectedCaseId}/close`))
      toast.success('Case closed')
      setConfirmOpen(false)
      reloadCase()
      reloadClearance()
      reloadCases()
    } catch (caught) {
      setConfirmOpen(false)
      toast.error(errorMessage(caught))
    }
  }

  const canClose = clearance?.is_clear === true && selectedCase?.status !== 'COMPLETED'
  const outstandingTooltip =
    clearance && !clearance.is_clear
      ? `Outstanding: ${clearance.outstanding_items.join('; ')}`
      : selectedCase?.status === 'COMPLETED'
        ? 'This case is already closed'
        : undefined

  return (
    <>
      <PageHeader
        title="Offboarding"
        description="Exit clearance across IT, HR, Finance, Facilities and the departing employee's manager."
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
            emptyTitle="No offboarding cases"
            emptyDescription="Cases open when an exit is recorded for an employee."
          >
            <div className="flex flex-col gap-2.5">
              {visibleCases.map((lifecycleCase) => {
                const done = lifecycleCase.tasks.filter((task) => task.status === 'DONE').length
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
                      Last day: {lifecycleCase.target_date ? formatDate(lifecycleCase.target_date) : '—'}
                    </p>
                    <p className="tabular text-micro text-stone-500">
                      {done} / {lifecycleCase.task_count} tasks done
                    </p>
                  </button>
                )
              })}
            </div>
          </DataState>
        </div>

        <div className="min-w-0 flex-1">
          {!selectedCaseId ? (
            <div className="card p-6">
              <EmptyState
                title="Select a case"
                description="Choose an offboarding case on the left to review its exit clearance."
              />
            </div>
          ) : (
            <DataState
              loading={caseLoading || clearanceLoading}
              error={caseError ?? clearanceError}
              onRetry={() => {
                reloadCase()
                reloadClearance()
              }}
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
                          {selectedCase.target_date ? ` · Last day ${formatDate(selectedCase.target_date)}` : ''}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge status={selectedCase.status} />
                        <span className="inline-block" title={outstandingTooltip}>
                          <button
                            type="button"
                            disabled={!canClose || closing}
                            onClick={() => setConfirmOpen(true)}
                            className="btn-primary"
                          >
                            {closing ? 'Closing…' : 'Close case'}
                          </button>
                        </span>
                      </div>
                    </div>
                  </div>

                  {clearance && !clearance.is_clear && clearance.outstanding_items.length > 0 && (
                    <Section title="Outstanding before this case can close">
                      <div className="card divide-y divide-red-100 border-red-200 bg-red-50/60">
                        {clearance.outstanding_items.map((item, index) => (
                          <div key={index} className="flex items-center gap-2 px-4 py-2.5 text-meta text-red-800">
                            <span aria-hidden="true">⚠</span>
                            {item}
                          </div>
                        ))}
                      </div>
                    </Section>
                  )}

                  <Section title="Exit clearance">
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
                      {(clearance?.departments ?? []).map((department) => (
                        <div key={department.department} className="card p-3.5">
                          <div className="flex items-center justify-between">
                            <p className="label-micro">{department.department}</p>
                            <StatusBadge status={department.is_clear ? 'DONE' : 'PENDING'} />
                          </div>
                          <p className="tabular mt-2 text-body text-stone-700">
                            {department.cleared} / {department.total} cleared
                          </p>
                          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-stone-100">
                            <div
                              className={`h-full rounded-full ${department.is_clear ? 'bg-emerald-500' : 'bg-amber-500'}`}
                              style={{
                                width: `${department.total > 0 ? Math.round((department.cleared / department.total) * 100) : 100}%`,
                              }}
                            />
                          </div>
                        </div>
                      ))}
                    </div>
                  </Section>

                  <Section title="Checklist tasks">
                    <div className="card overflow-hidden">
                      <DataState
                        loading={false}
                        isEmpty={selectedCase.tasks.length === 0}
                        emptyTitle="No checklist items"
                      >
                        <div className="divide-y divide-stone-100">
                          {selectedCase.tasks.map((task) => (
                            <div key={task.id} className="flex items-center justify-between gap-3 px-4 py-3">
                              <div className="min-w-0">
                                <p className="truncate text-body font-medium text-stone-800">{task.title}</p>
                                <p className="text-micro uppercase text-stone-500">{task.owning_department}</p>
                              </div>
                              <div className="flex items-center gap-3">
                                <span className="tabular text-meta text-stone-500">
                                  {task.due_date ? formatDate(task.due_date) : '—'}
                                </span>
                                <StatusBadge status={task.status} />
                              </div>
                            </div>
                          ))}
                        </div>
                      </DataState>
                    </div>
                  </Section>
                </>
              )}
            </DataState>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirm={closeCase}
        title="Close offboarding case"
        message="This finalises the exit record. This cannot be undone."
        confirmLabel="Close case"
        busy={closing}
      />
    </>
  )
}

import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'

import type { Column } from '@/components/DataTable'
import { DataTable } from '@/components/DataTable'
import { Select } from '@/components/FormField'
import { Modal } from '@/components/Modal'
import { PageHeader, Section } from '@/components/PageHeader'
import { StatSkeleton } from '@/components/States'
import { StatCard } from '@/components/StatCard'
import { Badge, StatusBadge } from '@/components/Badge'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { formatDate, formatMoney, formatMoneyCompact, formatNumber, formatPeriod } from '@/lib/format'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'

interface PayrollGroup {
  id: number
  name: string
  code: string
  is_active: boolean
}

interface PayrollRun {
  id: number
  payroll_group_id: number
  payroll_group_name: string | null
  period_year: number
  period_month: number
  period_label: string
  status: string
  total_gross: number
  total_net: number
  employee_count: number
  created_at: string
  has_negative_net: boolean
}

interface PayrollSummary {
  total_runs: number
  total_gross_ytd: number
  total_net_ytd: number
  runs_with_negative_net: number
  latest_run_status: string | null
}

const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
]

export default function PayrollRuns() {
  const navigate = useNavigate()
  const toast = useToast()

  const { data: summary, loading: summaryLoading } = useFetch<PayrollSummary>('/api/payroll/summary')
  const { data: runsPage, loading, error, reload } = useFetch<Page<PayrollRun>>('/api/payroll/runs?size=200')
  const { data: groupsPage } = useFetch<Page<PayrollGroup>>('/api/payroll/groups?size=200')
  const [run, busy] = useAction()

  const [modalOpen, setModalOpen] = useState(false)
  const [step, setStep] = useState<'form' | 'created'>('form')
  const [groupId, setGroupId] = useState('')
  const today = new Date()
  const [year, setYear] = useState(String(today.getFullYear()))
  const [month, setMonth] = useState(String(today.getMonth() + 1))
  const [formError, setFormError] = useState<string | null>(null)
  const [createdRun, setCreatedRun] = useState<PayrollRun | null>(null)

  const runs = runsPage?.items ?? []
  const activeGroups = (groupsPage?.items ?? []).filter((group) => group.is_active)

  const headcountPaid = useMemo(
    () => runs.filter((r) => r.status === 'PAID').reduce((sum, r) => sum + r.employee_count, 0),
    [runs],
  )

  function openModal() {
    setStep('form')
    setGroupId('')
    setYear(String(today.getFullYear()))
    setMonth(String(today.getMonth() + 1))
    setFormError(null)
    setCreatedRun(null)
    setModalOpen(true)
  }

  async function handleCreate(event: FormEvent) {
    event.preventDefault()
    setFormError(null)
    if (!groupId) {
      setFormError('Choose a payroll group.')
      return
    }
    try {
      const created = await run(() =>
        api.post<PayrollRun>('/api/payroll/runs', {
          payroll_group_id: Number(groupId),
          year: Number(year),
          month: Number(month),
        }),
      )
      setCreatedRun(created)
      setStep('created')
      reload()
    } catch (caught) {
      setFormError(errorMessage(caught))
    }
  }

  async function handleCalculateNow() {
    if (!createdRun) return
    try {
      const updated = await run(() => api.post<PayrollRun>(`/api/payroll/runs/${createdRun.id}/calculate`))
      setCreatedRun(updated)
      toast.success(`Payroll run for ${updated.period_label} calculated`)
      reload()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  const columns: Column<PayrollRun>[] = [
    {
      key: 'period',
      header: 'Period',
      sortValue: (row) => row.period_year * 100 + row.period_month,
      render: (row) => (
        <span className="font-medium text-stone-800">{formatPeriod(row.period_year, row.period_month)}</span>
      ),
    },
    {
      key: 'group',
      header: 'Group',
      sortValue: (row) => row.payroll_group_name ?? '',
      render: (row) => row.payroll_group_name ?? '—',
    },
    {
      key: 'status',
      header: 'Status',
      sortValue: (row) => row.status,
      render: (row) => (
        <div className="flex items-center gap-1.5">
          <StatusBadge status={row.status} />
          {row.has_negative_net && <Badge tone="danger">Negative net</Badge>}
        </div>
      ),
    },
    {
      key: 'headcount',
      header: 'Headcount',
      align: 'right',
      sortValue: (row) => row.employee_count,
      render: (row) => <span className="tabular">{formatNumber(row.employee_count)}</span>,
    },
    {
      key: 'gross',
      header: 'Total gross',
      align: 'right',
      sortValue: (row) => row.total_gross,
      render: (row) => <span className="tabular">{formatMoney(row.total_gross)}</span>,
    },
    {
      key: 'net',
      header: 'Total net',
      align: 'right',
      sortValue: (row) => row.total_net,
      render: (row) => <span className="tabular font-medium">{formatMoney(row.total_net)}</span>,
    },
    {
      key: 'created',
      header: 'Created',
      hideOnMobile: true,
      sortValue: (row) => row.created_at,
      render: (row) => <span className="text-meta text-stone-500">{formatDate(row.created_at)}</span>,
    },
  ]

  return (
    <>
      <PageHeader
        title="Payroll runs"
        description="Calculate, review and approve each pay cycle for Singapore Red Cross Society employees."
        actions={
          <button type="button" className="btn-primary" onClick={openModal}>
            New payroll run
          </button>
        }
      />

      <Section>
        {summaryLoading ? (
          <StatSkeleton count={4} />
        ) : (
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatCard label="Total gross (YTD)" value={formatMoneyCompact(summary?.total_gross_ytd)} />
            <StatCard label="Total net (YTD)" value={formatMoneyCompact(summary?.total_net_ytd)} />
            <StatCard label="Headcount paid" value={formatNumber(headcountPaid)} hint="Across paid runs" />
            <StatCard
              label="Runs needing review"
              value={formatNumber(summary?.runs_with_negative_net ?? 0)}
              tone={summary && summary.runs_with_negative_net > 0 ? 'danger' : 'neutral'}
              hint={summary && summary.runs_with_negative_net > 0 ? 'Negative net pay detected' : 'None flagged'}
            />
          </div>
        )}
      </Section>

      <DataTable
        rows={runs}
        columns={columns}
        rowKey={(row) => row.id}
        loading={loading}
        error={error}
        onRetry={reload}
        onRowClick={(row) => navigate(`/payroll/runs/${row.id}`)}
        emptyTitle="No payroll runs yet"
        emptyDescription="Start a payroll run for a group's pay period."
        emptyAction={
          <button type="button" className="btn-primary" onClick={openModal}>
            New payroll run
          </button>
        }
      />

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={step === 'form' ? 'New payroll run' : `Run for ${createdRun?.period_label ?? ''}`}
        description={
          step === 'form'
            ? 'Pick the payroll group and period. The run is calculated as soon as it is created.'
            : undefined
        }
        footer={
          step === 'form' ? (
            <>
              <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)} disabled={busy}>
                Cancel
              </button>
              <button type="submit" form="new-run-form" className="btn-primary" disabled={busy}>
                {busy ? 'Creating…' : 'Create run'}
              </button>
            </>
          ) : (
            <>
              {createdRun?.status === 'DRAFT' && (
                <button type="button" className="btn-secondary" onClick={handleCalculateNow} disabled={busy}>
                  {busy ? 'Calculating…' : 'Calculate now'}
                </button>
              )}
              <button
                type="button"
                className="btn-primary"
                onClick={() => {
                  setModalOpen(false)
                  if (createdRun) navigate(`/payroll/runs/${createdRun.id}`)
                }}
              >
                View run
              </button>
            </>
          )
        }
      >
        {step === 'form' ? (
          <form id="new-run-form" onSubmit={handleCreate} className="flex flex-col gap-4">
            <Select
              label="Payroll group"
              required
              placeholder="Choose a group"
              value={groupId}
              onChange={(event) => setGroupId(event.target.value)}
              options={activeGroups.map((group) => ({ value: group.id, label: `${group.name} (${group.code})` }))}
            />
            <div className="grid grid-cols-2 gap-3">
              <Select
                label="Year"
                value={year}
                onChange={(event) => setYear(event.target.value)}
                options={[today.getFullYear() - 1, today.getFullYear(), today.getFullYear() + 1].map((y) => ({
                  value: y,
                  label: String(y),
                }))}
              />
              <Select
                label="Month"
                value={month}
                onChange={(event) => setMonth(event.target.value)}
                options={MONTHS.map((name, index) => ({ value: index + 1, label: name }))}
              />
            </div>
            {formError && (
              <p className="text-meta text-red-600" role="alert">
                {formError}
              </p>
            )}
          </form>
        ) : (
          createdRun && (
            <div className="flex flex-col gap-3">
              <p className="text-body text-stone-600">
                Payroll run #{createdRun.id} for <strong>{formatPeriod(createdRun.period_year, createdRun.period_month)}</strong> was
                created with status <StatusBadge status={createdRun.status} />.
              </p>
              <dl className="grid grid-cols-2 gap-3 rounded-card border border-stone-200 bg-stone-50/60 p-3">
                <div>
                  <dt className="label-micro">Headcount</dt>
                  <dd className="tabular mt-1 text-body text-stone-800">{formatNumber(createdRun.employee_count)}</dd>
                </div>
                <div>
                  <dt className="label-micro">Total net</dt>
                  <dd className="tabular mt-1 text-body text-stone-800">{formatMoney(createdRun.total_net)}</dd>
                </div>
              </dl>
              {createdRun.status === 'DRAFT' && (
                <p className="text-meta text-stone-500">
                  This run has not been calculated yet — use “Calculate now” below, or from the run detail page.
                </p>
              )}
            </div>
          )
        )}
      </Modal>
    </>
  )
}


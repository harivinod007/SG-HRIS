import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { StatusBadge } from '@/components/Badge'
import type { Column } from '@/components/DataTable'
import { DataTable } from '@/components/DataTable'
import { Drawer } from '@/components/Modal'
import { PageHeader, Section } from '@/components/PageHeader'
import { Field, StatCard } from '@/components/StatCard'
import { EmptyState, ErrorState, LoadingBlock } from '@/components/States'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { formatDateTime, formatMoney, formatNumber, formatPeriod } from '@/lib/format'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'

interface PayrollRun {
  id: number
  payroll_group_id: number
  payroll_group_name: string | null
  period_year: number
  period_month: number
  period_label: string
  status: string
  total_gross: number
  total_deductions: number
  total_net: number
  total_cpf_employee: number
  total_cpf_employer: number
  employee_count: number
  has_negative_net: boolean
  calculation_errors: Record<string, unknown>[]
  created_at: string
  calculated_at: string | null
  approved_at: string | null
}

interface Payslip {
  id: number
  employee_id: number
  employee_name: string | null
  staff_no: string | null
  basic_salary: number
  allowances: number
  overtime_pay: number
  gross: number
  cpf_employee: number
  cpf_employer: number
  other_deductions: number
  total_deductions: number
  net_pay: number
  ordinary_wages: number
  additional_wages: number
  prorated: boolean
  remarks: string | null
}

export default function PayrollRunDetail() {
  const { id } = useParams<{ id: string }>()
  const toast = useToast()
  const [runAction, busy] = useAction()
  const [drawerPayslip, setDrawerPayslip] = useState<Payslip | null>(null)

  const {
    data: run,
    loading: runLoading,
    error: runError,
    reload: reloadRun,
  } = useFetch<PayrollRun>(id ? `/api/payroll/runs/${id}` : null, [id])

  const {
    data: payslipPage,
    loading: payslipsLoading,
    error: payslipsError,
    reload: reloadPayslips,
  } = useFetch<Page<Payslip>>(id ? `/api/payroll/runs/${id}/payslips?size=200` : null, [id])

  const payslips = payslipPage?.items ?? []

  async function handleCalculate() {
    if (!id) return
    try {
      await runAction(() => api.post<PayrollRun>(`/api/payroll/runs/${id}/calculate`))
      toast.success('Payroll run calculated')
      reloadRun()
      reloadPayslips()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  async function handleApprove() {
    if (!id) return
    try {
      await runAction(() => api.post<PayrollRun>(`/api/payroll/runs/${id}/approve`))
      toast.success('Payroll run approved')
      reloadRun()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  if (runLoading) {
    return (
      <>
        <PageHeader title="Payroll run" breadcrumbs={[{ label: 'Payroll runs', to: '/payroll/runs' }, { label: '…' }]} />
        <LoadingBlock />
      </>
    )
  }

  if (runError || !run) {
    return (
      <>
        <PageHeader title="Payroll run" breadcrumbs={[{ label: 'Payroll runs', to: '/payroll/runs' }]} />
        <ErrorState detail={runError ?? 'Payroll run not found'} onRetry={reloadRun} />
      </>
    )
  }

  const canCalculate = run.status === 'DRAFT' || run.status === 'CALCULATED'
  const calculateTitle = canCalculate
    ? 'Recalculate this run, replacing its payslips'
    : `This run is ${run.status.toLowerCase()} and cannot be recalculated`

  const canApprove = run.status === 'CALCULATED'
  let approveTitle = 'Approve this run'
  if (run.status === 'APPROVED') approveTitle = 'This run is already approved'
  else if (run.status === 'PAID') approveTitle = 'This run has already been paid'
  else if (run.status === 'DRAFT') approveTitle = 'Calculate the run before it can be approved'

  const canExport = run.status === 'APPROVED' || run.status === 'PAID'

  const columns: Column<Payslip>[] = [
    {
      key: 'employee',
      header: 'Employee',
      sortValue: (row) => row.employee_name ?? '',
      render: (row) => (
        <div>
          <p className="font-medium text-stone-800">{row.employee_name ?? `Employee ${row.employee_id}`}</p>
          <p className="text-meta text-stone-500">{row.staff_no ?? '—'}</p>
        </div>
      ),
    },
    {
      key: 'gross',
      header: 'Gross',
      align: 'right',
      sortValue: (row) => row.gross,
      render: (row) => <span className="tabular">{formatMoney(row.gross)}</span>,
    },
    {
      key: 'cpf_employee',
      header: 'CPF (employee)',
      align: 'right',
      sortValue: (row) => row.cpf_employee,
      render: (row) => <span className="tabular">{formatMoney(row.cpf_employee)}</span>,
    },
    {
      key: 'cpf_employer',
      header: 'CPF (employer)',
      align: 'right',
      sortValue: (row) => row.cpf_employer,
      render: (row) => <span className="tabular">{formatMoney(row.cpf_employer)}</span>,
    },
    {
      key: 'deductions',
      header: 'Deductions',
      align: 'right',
      sortValue: (row) => row.total_deductions,
      render: (row) => <span className="tabular">{formatMoney(row.total_deductions)}</span>,
    },
    {
      key: 'net',
      header: 'Net pay',
      align: 'right',
      sortValue: (row) => row.net_pay,
      render: (row) => (
        <span className={`tabular font-semibold ${row.net_pay < 0 ? 'text-red-600' : 'text-stone-800'}`}>
          {formatMoney(row.net_pay)}
        </span>
      ),
    },
  ]

  return (
    <>
      <PageHeader
        title={formatPeriod(run.period_year, run.period_month)}
        description={run.payroll_group_name ?? undefined}
        breadcrumbs={[{ label: 'Payroll runs', to: '/payroll/runs' }, { label: run.period_label }]}
        actions={
          <>
            <button type="button" className="btn-secondary" onClick={handleCalculate} disabled={busy} title={calculateTitle}>
              {busy ? 'Working…' : 'Calculate'}
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={handleApprove}
              disabled={busy || !canApprove}
              title={approveTitle}
            >
              Approve
            </button>
            <Link
              to={`/payroll/statutory-filings?run=${run.id}`}
              className={`btn-secondary ${!canExport ? 'pointer-events-none opacity-50' : ''}`}
              title={canExport ? 'Generate statutory files for this run' : 'Approve the run before generating statutory files'}
              aria-disabled={!canExport}
            >
              Export
            </Link>
          </>
        }
      />

      <div className="mb-6 flex flex-wrap items-center gap-2">
        <StatusBadge status={run.status} />
        {run.has_negative_net && (
          <span className="inline-flex items-center gap-1 rounded-full bg-red-50 px-2 py-0.5 text-micro font-semibold uppercase text-red-700 ring-1 ring-inset ring-red-200">
            Negative net pay
          </span>
        )}
      </div>

      {run.has_negative_net && (
        <div className="mb-6 rounded-card border border-red-200 bg-red-50 p-4" role="alert">
          <p className="text-heading text-red-800">Review required: negative net pay</p>
          <p className="mt-1 text-meta text-red-700">
            One or more payslips in this run resolve to a negative net pay after deductions. Review the payslip
            grid below before approving this run.
          </p>
        </div>
      )}

      {run.calculation_errors && run.calculation_errors.length > 0 && (
        <div className="mb-6 rounded-card border border-amber-300 bg-amber-50 p-4" role="alert">
          <p className="text-heading text-amber-900">
            {run.calculation_errors.length} calculation {run.calculation_errors.length === 1 ? 'error' : 'errors'}
          </p>
          <p className="mt-1 text-meta text-amber-800">
            These employees were not included in the run because calculation failed for them.
          </p>
          <ul className="mt-3 flex flex-col gap-2">
            {run.calculation_errors.map((entry, index) => (
              <li key={index} className="rounded-lg bg-white/60 px-3 py-2 text-meta text-amber-900">
                {Object.entries(entry).map(([key, value]) => (
                  <span key={key} className="mr-3">
                    <strong>{key}:</strong> {String(value)}
                  </span>
                ))}
              </li>
            ))}
          </ul>
        </div>
      )}

      <Section title="Run totals">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatCard label="Headcount" value={formatNumber(run.employee_count)} />
          <StatCard label="Total gross" value={formatMoney(run.total_gross)} />
          <StatCard label="Total CPF (employee + employer)" value={formatMoney(run.total_cpf_employee + run.total_cpf_employer)} />
          <StatCard label="Total net" value={formatMoney(run.total_net)} tone={run.has_negative_net ? 'danger' : 'neutral'} />
        </div>
      </Section>

      <Section
        title="Payslips"
        description={`Calculated ${formatDateTime(run.calculated_at)} · Approved ${formatDateTime(run.approved_at)}`}
      >
        {payslips.length === 0 && !payslipsLoading && !payslipsError ? (
          <div className="card">
            <EmptyState
              title="This run has not been calculated yet"
              description="Calculate the run to generate payslips for every eligible employee in the group."
              action={
                <button type="button" className="btn-primary" onClick={handleCalculate} disabled={busy}>
                  {busy ? 'Calculating…' : 'Calculate now'}
                </button>
              }
            />
          </div>
        ) : (
          <DataTable
            rows={payslips}
            columns={columns}
            rowKey={(row) => row.id}
            loading={payslipsLoading}
            error={payslipsError}
            onRetry={reloadPayslips}
            onRowClick={setDrawerPayslip}
            emptyTitle="No payslips"
          />
        )}
      </Section>

      <Drawer
        open={drawerPayslip !== null}
        onClose={() => setDrawerPayslip(null)}
        title={drawerPayslip ? drawerPayslip.employee_name ?? `Employee ${drawerPayslip.employee_id}` : 'Payslip'}
      >
        {drawerPayslip && (
          <div className="flex flex-col gap-5">
            <div>
              <p className="label-micro">CPF wage breakdown</p>
              <dl className="mt-2 grid grid-cols-2 gap-3">
                <Field label="Ordinary wages">{formatMoney(drawerPayslip.ordinary_wages)}</Field>
                <Field label="Additional wages">{formatMoney(drawerPayslip.additional_wages)}</Field>
                <Field label="CPF (employee)">{formatMoney(drawerPayslip.cpf_employee)}</Field>
                <Field label="CPF (employer)">{formatMoney(drawerPayslip.cpf_employer)}</Field>
              </dl>
            </div>
            <div>
              <p className="label-micro">Pay components</p>
              <dl className="mt-2 grid grid-cols-2 gap-3">
                <Field label="Basic salary">{formatMoney(drawerPayslip.basic_salary)}</Field>
                <Field label="Allowances">{formatMoney(drawerPayslip.allowances)}</Field>
                <Field label="Overtime pay">{formatMoney(drawerPayslip.overtime_pay)}</Field>
                <Field label="Other deductions">{formatMoney(drawerPayslip.other_deductions)}</Field>
                <Field label="Gross">{formatMoney(drawerPayslip.gross)}</Field>
                <Field label="Net pay">{formatMoney(drawerPayslip.net_pay)}</Field>
                <Field label="Prorated">{drawerPayslip.prorated ? 'Yes' : 'No'}</Field>
                <Field label="Staff no.">{drawerPayslip.staff_no ?? '—'}</Field>
              </dl>
            </div>
            {drawerPayslip.remarks && (
              <div>
                <p className="label-micro">Remarks</p>
                <p className="mt-1 text-body text-stone-700">{drawerPayslip.remarks}</p>
              </div>
            )}
          </div>
        )}
      </Drawer>
    </>
  )
}

import { useEffect, useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { DataState } from '@/components/States'
import { StatCard, Field } from '@/components/StatCard'
import { useFetch } from '@/lib/useApi'
import { api, ApiError } from '@/lib/api'
import type { Page } from '@/lib/api'
import { formatMoney } from '@/lib/format'

interface PayslipLine {
  id: number
  line_type: string
  description: string
  amount: number
}

interface PayslipRow {
  id: number
  payroll_run_id: number
  basic_salary: number
  allowances: number
  overtime_pay: number
  gross: number
  cpf_employee: number
  cpf_employer: number
  other_deductions: number
  total_deductions: number
  net_pay: number
  prorated: boolean
  remarks: string | null
  lines: PayslipLine[]
}

interface PayrollRun {
  period_label: string
  period_start: string
  period_end: string
  status: string
}

const SIZE = 12

export default function MyPayslips() {
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<PayslipRow | null>(null)

  const {
    data: payslipPage,
    loading,
    error,
    reload,
  } = useFetch<Page<PayslipRow>>(`/api/payroll/payslips/me?page=${page}&size=${SIZE}`, [page])

  // The payslip payload itself carries no period label (only `payroll_run_id`), and the
  // run-detail endpoint is payroll-role-only. Try it anyway — HR/payroll roles reading
  // their own payslips get a real period label; a plain employee falls back to the run
  // number, which is still an honest, non-fabricated identifier.
  const [period, setPeriod] = useState<PayrollRun | null>(null)
  const [periodUnavailable, setPeriodUnavailable] = useState(false)

  useEffect(() => {
    if (!selected) {
      setPeriod(null)
      setPeriodUnavailable(false)
      return
    }
    let cancelled = false
    setPeriod(null)
    setPeriodUnavailable(false)
    api
      .get<PayrollRun>(`/api/payroll/runs/${selected.payroll_run_id}`)
      .then((run) => {
        if (!cancelled) setPeriod(run)
      })
      .catch((caught: unknown) => {
        if (cancelled) return
        if (caught instanceof ApiError && caught.status === 403) setPeriodUnavailable(true)
      })
    return () => {
      cancelled = true
    }
  }, [selected])

  if (selected) {
    return (
      <>
        <PageHeader
          title="Payslip"
          breadcrumbs={[{ label: 'My payslips', to: '/my-payslips' }, { label: period?.period_label ?? `Run #${selected.payroll_run_id}` }]}
          actions={
            <div className="flex gap-2 print:hidden">
              <button type="button" className="btn-secondary" onClick={() => setSelected(null)}>
                Back to list
              </button>
              <button type="button" className="btn-primary" onClick={() => window.print()}>
                Print
              </button>
            </div>
          }
        />

        <div className="card p-5 print:border-0 print:p-0 print:shadow-none">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-stone-200 pb-4">
            <div>
              <p className="text-title text-stone-900">
                {period?.period_label ?? `Payroll run #${selected.payroll_run_id}`}
              </p>
              {period ? (
                <p className="mt-0.5 text-meta text-stone-500">
                  {period.period_start} – {period.period_end}
                </p>
              ) : periodUnavailable ? (
                <p className="mt-0.5 text-meta text-stone-400">Period detail is not visible to your role.</p>
              ) : null}
              {selected.prorated && <p className="mt-0.5 text-micro uppercase text-amber-600">Prorated</p>}
            </div>
            <StatCard label="Net pay" value={formatMoney(selected.net_pay)} tone="brand" />
          </div>

          <div className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3">
            <Field label="Basic salary">{formatMoney(selected.basic_salary)}</Field>
            <Field label="Allowances">{formatMoney(selected.allowances)}</Field>
            <Field label="Overtime pay">{formatMoney(selected.overtime_pay)}</Field>
            <Field label="Gross">{formatMoney(selected.gross)}</Field>
            <Field label="CPF (employee)">{formatMoney(selected.cpf_employee)}</Field>
            <Field label="CPF (employer)">{formatMoney(selected.cpf_employer)}</Field>
            <Field label="Other deductions">{formatMoney(selected.other_deductions)}</Field>
            <Field label="Total deductions">{formatMoney(selected.total_deductions)}</Field>
            <Field label="Net pay">{formatMoney(selected.net_pay)}</Field>
          </div>

          {selected.lines.length > 0 && (
            <div className="mt-6 border-t border-stone-200 pt-4">
              <p className="label-micro mb-2">Itemised lines</p>
              <ul className="divide-y divide-stone-100">
                {selected.lines.map((line) => (
                  <li key={line.id} className="flex items-center justify-between gap-3 py-2">
                    <span className="min-w-0 truncate text-meta text-stone-700">{line.description}</span>
                    <span className="tabular shrink-0 text-meta font-medium text-stone-800">
                      {formatMoney(line.amount)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {selected.remarks && (
            <p className="mt-4 text-meta text-stone-500">{selected.remarks}</p>
          )}
        </div>
      </>
    )
  }

  return (
    <>
      <PageHeader title="My payslips" description="Your pay history, most recent first." />

      <div className="card overflow-hidden">
        <DataState
          loading={loading}
          error={error}
          isEmpty={(payslipPage?.items ?? []).length === 0}
          onRetry={reload}
          emptyTitle="No payslips yet"
          emptyDescription="Your payslips will appear here once a payroll run including you has been finalised."
        >
          <ul className="divide-y divide-stone-100">
            {(payslipPage?.items ?? []).map((payslip) => (
              <li key={payslip.id}>
                <button
                  type="button"
                  onClick={() => setSelected(payslip)}
                  className="flex min-h-[40px] w-full items-center justify-between gap-3 px-4 py-3.5 text-left transition-colors hover:bg-brand-50/40"
                >
                  <span className="min-w-0">
                    <span className="block text-meta font-semibold text-stone-800">
                      Payroll run #{payslip.payroll_run_id}
                    </span>
                    {payslip.prorated && <span className="text-micro uppercase text-amber-600">Prorated</span>}
                  </span>
                  <span className="tabular shrink-0 text-body font-semibold text-stone-900">
                    {formatMoney(payslip.net_pay)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </DataState>
      </div>

      {payslipPage && payslipPage.total > SIZE && (
        <div className="mt-3 flex items-center justify-between gap-3">
          <button type="button" className="btn-secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
            Previous
          </button>
          <span className="tabular text-meta text-stone-500">
            Page {payslipPage.page} of {Math.max(1, Math.ceil(payslipPage.total / SIZE))}
          </span>
          <button
            type="button"
            className="btn-secondary"
            disabled={page * SIZE >= payslipPage.total}
            onClick={() => setPage((p) => p + 1)}
          >
            Next
          </button>
        </div>
      )}
    </>
  )
}

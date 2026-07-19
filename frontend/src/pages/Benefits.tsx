import { useMemo, useState } from 'react'

import { Badge } from '@/components/Badge'
import { ConfirmDialog } from '@/components/Modal'
import { PageHeader, Section } from '@/components/PageHeader'
import { DataState, StatSkeleton } from '@/components/States'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { formatDate, formatMoney } from '@/lib/format'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'

interface BenefitPlan {
  id: number
  name: string
  code: string
  provider: string | null
  coverage_summary: string | null
  annual_value: number
  employee_contribution: number
  is_active: boolean
}

interface BenefitEnrolment {
  id: number
  employee_id: number
  benefit_plan_id: number
  benefit_plan_name: string
  enrolled_on: string
  ends_on: string | null
  is_active: boolean
}

export default function Benefits() {
  const toast = useToast()
  const [run, busy] = useAction()
  const [withdrawTarget, setWithdrawTarget] = useState<BenefitEnrolment | null>(null)

  const {
    data: plansPage,
    loading: plansLoading,
    error: plansError,
  } = useFetch<Page<BenefitPlan>>('/api/benefits/plans?size=200')
  const plans = plansPage?.items ?? []

  const {
    data: enrolments,
    loading: enrolmentsLoading,
    error: enrolmentsError,
    reload: reloadEnrolments,
  } = useFetch<BenefitEnrolment[]>('/api/benefits/enrolments/me')

  const activeEnrolmentByPlan = useMemo(() => {
    const map = new Map<number, BenefitEnrolment>()
    for (const enrolment of enrolments ?? []) {
      if (enrolment.is_active) map.set(enrolment.benefit_plan_id, enrolment)
    }
    return map
  }, [enrolments])

  async function handleEnrol(plan: BenefitPlan) {
    try {
      await run(() => api.post('/api/benefits/enrol', { benefit_plan_id: plan.id }))
      toast.success(`Enrolled in ${plan.name}`)
      reloadEnrolments()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  async function confirmWithdraw() {
    if (!withdrawTarget) return
    try {
      await run(() => api.post(`/api/benefits/enrolments/${withdrawTarget.id}/withdraw`))
      toast.success(`Withdrawn from ${withdrawTarget.benefit_plan_name}`)
      setWithdrawTarget(null)
      reloadEnrolments()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  return (
    <>
      <PageHeader title="Benefits" description="Browse available benefit plans and manage your enrolments." />

      <Section title="Available plans">
        {plansLoading ? (
          <StatSkeleton count={3} />
        ) : (
          <DataState loading={false} error={plansError} isEmpty={plans.length === 0} emptyTitle="No benefit plans configured">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {plans.map((plan) => {
                const enrolment = activeEnrolmentByPlan.get(plan.id)
                const enrolled = Boolean(enrolment)
                return (
                  <div key={plan.id} className="card flex flex-col gap-3 p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-heading text-stone-900">{plan.name}</p>
                        {plan.provider && <p className="text-meta text-stone-500">{plan.provider}</p>}
                      </div>
                      {!plan.is_active && <Badge tone="neutral">Inactive</Badge>}
                      {enrolled && <Badge tone="success">Enrolled</Badge>}
                    </div>
                    {plan.coverage_summary && <p className="text-meta text-stone-600">{plan.coverage_summary}</p>}
                    <dl className="mt-1 grid grid-cols-2 gap-2 border-t border-stone-100 pt-3">
                      <div>
                        <dt className="label-micro">Annual value</dt>
                        <dd className="tabular mt-0.5 text-body text-stone-800">{formatMoney(plan.annual_value)}</dd>
                      </div>
                      <div>
                        <dt className="label-micro">Your contribution</dt>
                        <dd className="tabular mt-0.5 text-body text-stone-800">{formatMoney(plan.employee_contribution)}</dd>
                      </div>
                    </dl>
                    <div className="mt-auto pt-2">
                      {enrolled ? (
                        <button
                          type="button"
                          className="btn-secondary w-full"
                          disabled={busy}
                          onClick={() => enrolment && setWithdrawTarget(enrolment)}
                        >
                          Withdraw
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="btn-primary w-full"
                          disabled={busy || !plan.is_active}
                          title={!plan.is_active ? 'This plan is not currently active' : undefined}
                          onClick={() => handleEnrol(plan)}
                        >
                          Enrol
                        </button>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </DataState>
        )}
      </Section>

      <Section title="Your enrolments">
        <div className="card overflow-hidden">
          <DataState
            loading={enrolmentsLoading}
            error={enrolmentsError}
            isEmpty={(enrolments ?? []).length === 0}
            emptyTitle="No active enrolments"
            emptyDescription="Enrol in a plan above to see it listed here."
          >
            <div className="overflow-x-auto">
              <table className="w-full border-collapse">
                <thead className="border-b border-stone-200 bg-stone-50/60">
                  <tr>
                    <th className="th">Plan</th>
                    <th className="th">Enrolled on</th>
                    <th className="th">Ends on</th>
                    <th className="th text-center">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {(enrolments ?? []).map((enrolment) => (
                    <tr key={enrolment.id}>
                      <td className="td font-medium text-stone-800">{enrolment.benefit_plan_name}</td>
                      <td className="td">{formatDate(enrolment.enrolled_on)}</td>
                      <td className="td">{enrolment.ends_on ? formatDate(enrolment.ends_on) : '—'}</td>
                      <td className="td text-center">
                        {enrolment.is_active ? <Badge tone="success">Active</Badge> : <Badge tone="neutral">Withdrawn</Badge>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </DataState>
        </div>
      </Section>

      <ConfirmDialog
        open={withdrawTarget !== null}
        onClose={() => setWithdrawTarget(null)}
        onConfirm={confirmWithdraw}
        title="Withdraw from benefit plan"
        message={`Withdraw from ${withdrawTarget?.benefit_plan_name ?? ''}? This ends your enrolment as of today; your history is kept.`}
        confirmLabel="Withdraw"
        tone="danger"
        busy={busy}
      />
    </>
  )
}

import { useMemo, useState } from 'react'

import { Select } from '@/components/FormField'
import { PageHeader, Section } from '@/components/PageHeader'
import { BarRow } from '@/components/StatCard'
import { DataState } from '@/components/States'
import { useAuth } from '@/lib/auth'
import { formatDays } from '@/lib/format'
import { useFetch } from '@/lib/useApi'

interface LeaveBalance {
  employee_id: number
  employee_name: string
  leave_type_id: number
  leave_type_name: string
  year: number
  entitled_days: string
  carried_forward_days: string
  taken_days: string
  pending_days: string
  available_days: string
}

interface OrgChartNode {
  id: number
  full_name: string
  reports: OrgChartNode[]
}

function flatten(nodes: OrgChartNode[]): { id: number; full_name: string }[] {
  const out: { id: number; full_name: string }[] = []
  for (const node of nodes) {
    out.push({ id: node.id, full_name: node.full_name })
    out.push(...flatten(node.reports))
  }
  return out
}

function findNode(nodes: OrgChartNode[], id: number): OrgChartNode | null {
  for (const node of nodes) {
    if (node.id === id) return node
    const found = findNode(node.reports, id)
    if (found) return found
  }
  return null
}

function num(value: string): number {
  const parsed = Number.parseFloat(value)
  return Number.isNaN(parsed) ? 0 : parsed
}

function BalanceTable({ balances, loading, error }: { balances: LeaveBalance[]; loading: boolean; error: string | null }) {
  return (
    <div className="card overflow-hidden">
      <DataState loading={loading} error={error} isEmpty={balances.length === 0} emptyTitle="No leave balances">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse">
            <thead className="border-b border-stone-200 bg-stone-50/60">
              <tr>
                <th className="th">Leave type</th>
                <th className="th text-right">Entitled</th>
                <th className="th text-right">Carried forward</th>
                <th className="th text-right">Taken</th>
                <th className="th text-right">Pending</th>
                <th className="th text-right">Available</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100">
              {balances.map((balance) => (
                <tr key={balance.leave_type_id}>
                  <td className="td font-medium text-stone-800">{balance.leave_type_name}</td>
                  <td className="td tabular text-right">{formatDays(balance.entitled_days)}</td>
                  <td className="td tabular text-right">{formatDays(balance.carried_forward_days)}</td>
                  <td className="td tabular text-right">{formatDays(balance.taken_days)}</td>
                  <td className="td tabular text-right">{formatDays(balance.pending_days)}</td>
                  <td className="td tabular text-right font-semibold">{formatDays(balance.available_days)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DataState>
    </div>
  )
}

function BalanceBars({ balances }: { balances: LeaveBalance[] }) {
  if (balances.length === 0) return null
  return (
    <div className="card p-4">
      {balances.map((balance) => {
        const entitled = num(balance.entitled_days) + num(balance.carried_forward_days)
        const consumed = num(balance.taken_days) + num(balance.pending_days)
        return (
          <BarRow
            key={balance.leave_type_id}
            label={balance.leave_type_name}
            value={consumed}
            max={Math.max(entitled, consumed, 1)}
            display={`${formatDays(consumed)}/${formatDays(entitled)}`}
            tone={consumed > entitled ? 'danger' : 'brand'}
          />
        )
      })}
    </div>
  )
}

export default function LeaveBalances() {
  const { user, hasRole } = useAuth()
  const canViewTeam = hasRole('MANAGER', 'HR_MANAGER', 'HR_EXEC', 'ADMIN')
  const isHr = hasRole('HR_MANAGER', 'HR_EXEC', 'ADMIN')

  const [selectedEmployeeId, setSelectedEmployeeId] = useState('')

  const {
    data: myBalances,
    loading: myLoading,
    error: myError,
  } = useFetch<LeaveBalance[]>('/api/leave/balances/me')

  const { data: orgChart } = useFetch<OrgChartNode[]>(canViewTeam ? '/api/employees/org-chart' : null)

  const employeeOptions = useMemo(() => {
    if (!orgChart) return []
    if (isHr) return flatten(orgChart)
    const ownNode = user?.employee_id ? findNode(orgChart, user.employee_id) : null
    return ownNode ? flatten(ownNode.reports) : []
  }, [orgChart, isHr, user])

  const {
    data: teamBalances,
    loading: teamLoading,
    error: teamError,
  } = useFetch<LeaveBalance[]>(
    selectedEmployeeId ? `/api/leave/balances?employee_id=${selectedEmployeeId}` : null,
    [selectedEmployeeId],
  )

  return (
    <>
      <PageHeader
        title="Leave balances"
        description="Entitlement, usage and remaining balance by leave type for the current year."
      />

      <Section title="Your balances">
        <div className="mb-4">
          <BalanceBars balances={myBalances ?? []} />
        </div>
        <BalanceTable balances={myBalances ?? []} loading={myLoading} error={myError} />
      </Section>

      {canViewTeam && (
        <Section
          title={isHr ? 'Any employee' : 'Your direct reports'}
          description={isHr ? 'Look up any employee’s leave balance.' : 'Look up a direct report’s leave balance.'}
        >
          <div className="mb-4 max-w-sm">
            <Select
              label="Employee"
              placeholder={employeeOptions.length === 0 ? 'No employees available' : 'Choose an employee'}
              value={selectedEmployeeId}
              onChange={(event) => setSelectedEmployeeId(event.target.value)}
              options={employeeOptions
                .filter((option) => option.id !== user?.employee_id)
                .map((option) => ({ value: option.id, label: option.full_name }))}
            />
          </div>
          {selectedEmployeeId && (
            <>
              <div className="mb-4">
                <BalanceBars balances={teamBalances ?? []} />
              </div>
              <BalanceTable balances={teamBalances ?? []} loading={teamLoading} error={teamError} />
            </>
          )}
        </Section>
      )}
    </>
  )
}

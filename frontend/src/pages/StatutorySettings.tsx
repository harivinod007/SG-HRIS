import { PageHeader, Section } from '@/components/PageHeader'
import { DataState, StatSkeleton } from '@/components/States'
import { useFetch } from '@/lib/useApi'
import { formatDate } from '@/lib/format'

interface CpfRateRow {
  effective_from: string
  age_band: string
  wage_band: string
  employer_pct: string
  employee_pct: string
  graduated_employee_factor: string
}

interface CeilingRow {
  effective_from: string
  amount: string
}

interface StatutoryConfig {
  review_before_production: boolean
  source: string
  cpf_rate_table: CpfRateRow[]
  ow_ceiling_table: CeilingRow[]
  aw_annual_base_table: CeilingRow[]
  ir8a_fields: Record<string, string>[]
  ir21_fields: Record<string, string>[]
  overtime_multipliers: Record<string, string>
  standard_monthly_hours: string
}

export default function StatutorySettings() {
  const { data: config, loading, error, reload } = useFetch<StatutoryConfig>('/api/admin/statutory-settings')

  return (
    <>
      <PageHeader
        title="Statutory settings"
        description="CPF, IRAS and GIRO configuration currently applied by the payroll engine."
      />

      {config?.review_before_production && (
        <div
          role="alert"
          className="mb-6 rounded-card border border-red-200 bg-red-50 p-4 text-stone-800 shadow-card"
        >
          <div className="flex items-start gap-3">
            <div className="mt-0.5 shrink-0 text-red-600">
              <svg viewBox="0 0 24 24" fill="none" className="h-5 w-5" aria-hidden="true">
                <path
                  d="M12 8v5m0 3h.01M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18Z"
                  stroke="currentColor"
                  strokeWidth="1.6"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </div>
            <div>
              <p className="text-heading font-semibold text-red-800">Review before production</p>
              <p className="mt-1 text-body text-red-700">
                The CPF, IRAS and GIRO values below are demonstration configuration. They must be
                verified against the current published rates and file specifications from CPF Board,
                IRAS and the receiving bank before any live payroll run.
              </p>
              <p className="mt-2 text-meta text-red-700">Source: {config?.source ?? '—'}</p>
            </div>
          </div>
        </div>
      )}

      <DataState
        loading={loading}
        error={error}
        isEmpty={!config}
        onRetry={reload}
        emptyTitle="No statutory configuration"
        skeleton={<StatSkeleton count={4} />}
      >
        <div className="grid gap-6">
          <Section
            title="Standard monthly hours"
            actions={
              <span className="text-heading text-stone-900">
                {config?.standard_monthly_hours ?? '—'} hours
              </span>
            }
          >
            <p className="text-body text-stone-600">
              The reference hours used for overtime calculations and part-time pro-ration.
            </p>
          </Section>

          <Section title="CPF contribution rates">
            <div className="card overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead className="border-b border-stone-200 bg-stone-50/60">
                    <tr>
                      <th className="th text-left">Effective from</th>
                      <th className="th text-left">Age band</th>
                      <th className="th text-left">Wage band</th>
                      <th className="th text-right">Employer %</th>
                      <th className="th text-right">Employee %</th>
                      <th className="th text-right">Graduated factor</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100">
                    {(config?.cpf_rate_table ?? []).map((row, index) => (
                      <tr key={index}>
                        <td className="td tabular">{formatDate(row.effective_from)}</td>
                        <td className="td">{row.age_band}</td>
                        <td className="td">{row.wage_band}</td>
                        <td className="td tabular text-right">{row.employer_pct}%</td>
                        <td className="td tabular text-right">{row.employee_pct}%</td>
                        <td className="td tabular text-right">{row.graduated_employee_factor}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </Section>

          <div className="grid gap-6 lg:grid-cols-2">
            <Section title="Ordinary Wage ceiling">
              <div className="card overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse">
                    <thead className="border-b border-stone-200 bg-stone-50/60">
                      <tr>
                        <th className="th text-left">Effective from</th>
                        <th className="th text-right">Amount (SGD)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-stone-100">
                      {(config?.ow_ceiling_table ?? []).map((row, index) => (
                        <tr key={index}>
                          <td className="td tabular">{formatDate(row.effective_from)}</td>
                          <td className="td tabular text-right">${row.amount}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </Section>

            <Section title="Additional Wage annual base">
              <div className="card overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse">
                    <thead className="border-b border-stone-200 bg-stone-50/60">
                      <tr>
                        <th className="th text-left">Effective from</th>
                        <th className="th text-right">Amount (SGD)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-stone-100">
                      {(config?.aw_annual_base_table ?? []).map((row, index) => (
                        <tr key={index}>
                          <td className="td tabular">{formatDate(row.effective_from)}</td>
                          <td className="td tabular text-right">${row.amount}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </Section>
          </div>

          <Section title="Overtime multipliers">
            <div className="card overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead className="border-b border-stone-200 bg-stone-50/60">
                    <tr>
                      <th className="th text-left">Scenario</th>
                      <th className="th text-right">Multiplier</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100">
                    {Object.entries(config?.overtime_multipliers ?? {}).map(([key, value]) => (
                      <tr key={key}>
                        <td className="td">{key.replace(/_/g, ' ')}</td>
                        <td className="td tabular text-right">{value}x</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </Section>

          <Section title="IR8A fields">
            <div className="card overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead className="border-b border-stone-200 bg-stone-50/60">
                    <tr>
                      {Object.keys(config?.ir8a_fields[0] ?? {}).map((key) => (
                        <th key={key} className="th text-left">{key.replace(/_/g, ' ')}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100">
                    {(config?.ir8a_fields ?? []).map((row, index) => (
                      <tr key={index}>
                        {Object.entries(row).map(([key, value]) => (
                          <td key={key} className="td">{String(value)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </Section>

          <Section title="IR21 fields">
            <div className="card overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead className="border-b border-stone-200 bg-stone-50/60">
                    <tr>
                      {Object.keys(config?.ir21_fields[0] ?? {}).map((key) => (
                        <th key={key} className="th text-left">{key.replace(/_/g, ' ')}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100">
                    {(config?.ir21_fields ?? []).map((row, index) => (
                      <tr key={index}>
                        {Object.entries(row).map(([key, value]) => (
                          <td key={key} className="td">{String(value)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </Section>
        </div>
      </DataState>
    </>
  )
}

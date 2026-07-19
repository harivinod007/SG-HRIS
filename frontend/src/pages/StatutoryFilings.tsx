import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import type { Column } from '@/components/DataTable'
import { DataTable } from '@/components/DataTable'
import { Select, TextInput } from '@/components/FormField'
import { PageHeader, Section } from '@/components/PageHeader'
import { useToast } from '@/components/Toast'
import { ApiError, getToken, withQuery } from '@/lib/api'
import { formatDateTime, formatMoney, formatPeriod } from '@/lib/format'
import { errorMessage, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'

interface PayrollRun {
  id: number
  payroll_group_name: string | null
  period_year: number
  period_month: number
  status: string
}

interface StatutoryFiling {
  id: number
  payroll_run_id: number
  filing_type: string
  file_name: string
  record_count: number
  hash_total_cents: number
  generated_at: string
}

const FILE_KINDS: { kind: 'ir8a' | 'ir21' | 'giro'; label: string; description: string }[] = [
  { kind: 'ir8a', label: 'Generate IR8A', description: 'Annual employment income statement for every employee in the run.' },
  { kind: 'ir21', label: 'Generate IR21', description: 'Tax clearance for a cessating employee (required for a resignation/termination within the period).' },
  { kind: 'giro', label: 'Generate GIRO', description: 'Bank payment instruction file for net pay disbursement.' },
]

/**
 * POST a statutory-file generation request and trigger a browser download of the response.
 *
 * `api.download` in lib/api.ts only issues a GET request, but
 * `POST /api/payroll/runs/{run_id}/files/{kind}` both records the generation (audit trail)
 * and streams the file — it must be a POST. This mirrors `api.download`'s blob/anchor
 * handling locally rather than editing the frozen shared client.
 */
async function downloadGeneratedFile(path: string, fallbackName: string): Promise<void> {
  const apiBase = (import.meta.env.VITE_API_BASE as string | undefined) ?? ''
  const token = getToken()
  const headers = new Headers()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  const response = await fetch(`${apiBase}${path}`, { method: 'POST', headers }).catch(() => {
    throw new ApiError(0, 'Cannot reach the HRIS server. Check that the backend is running.')
  })
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try {
      const body = await response.json()
      if (typeof body?.detail === 'string') detail = body.detail
    } catch {
      // Non-JSON error body — keep the status line.
    }
    throw new ApiError(response.status, detail)
  }

  const disposition = response.headers.get('Content-Disposition') ?? ''
  const match = /filename="?([^"]+)"?/.exec(disposition)
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = match?.[1] ?? fallbackName
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

export default function StatutoryFilings() {
  const toast = useToast()
  const [searchParams, setSearchParams] = useSearchParams()
  const [employeeIdOverride, setEmployeeIdOverride] = useState('')
  const [busyKind, setBusyKind] = useState<string | null>(null)

  const { data: runsPage, loading: runsLoading, error: runsError } = useFetch<Page<PayrollRun>>(
    '/api/payroll/runs?size=200',
  )
  const eligibleRuns = useMemo(
    () => (runsPage?.items ?? []).filter((run) => run.status === 'APPROVED' || run.status === 'PAID'),
    [runsPage],
  )

  const selectedId = searchParams.get('run') ?? ''
  const selectedRun = eligibleRuns.find((run) => String(run.id) === selectedId) ?? null

  const {
    data: files,
    loading: filesLoading,
    error: filesError,
    reload: reloadFiles,
  } = useFetch<StatutoryFiling[]>(selectedId ? `/api/payroll/runs/${selectedId}/files` : null, [selectedId])

  function selectRun(id: string) {
    if (id) setSearchParams({ run: id })
    else setSearchParams({})
  }

  async function handleGenerate(kind: 'ir8a' | 'ir21' | 'giro') {
    if (!selectedId) return
    setBusyKind(kind)
    try {
      const query = kind === 'ir21' && employeeIdOverride ? { employee_id: Number(employeeIdOverride) } : undefined
      const path = withQuery(`/api/payroll/runs/${selectedId}/files/${kind}`, query)
      await downloadGeneratedFile(path, `${kind}-run-${selectedId}`)
      toast.success(`${kind.toUpperCase()} file generated and downloaded`)
      reloadFiles()
    } catch (caught) {
      toast.error(errorMessage(caught))
    } finally {
      setBusyKind(null)
    }
  }

  const columns: Column<StatutoryFiling>[] = [
    { key: 'type', header: 'Type', render: (row) => row.filing_type },
    { key: 'name', header: 'File', render: (row) => row.file_name },
    {
      key: 'records',
      header: 'Records',
      align: 'right',
      render: (row) => <span className="tabular">{row.record_count}</span>,
    },
    {
      key: 'hash',
      header: 'Hash total',
      align: 'right',
      render: (row) => <span className="tabular">{formatMoney(row.hash_total_cents)}</span>,
    },
    {
      key: 'generated',
      header: 'Generated',
      render: (row) => <span className="text-meta text-stone-500">{formatDateTime(row.generated_at)}</span>,
    },
  ]

  return (
    <>
      <PageHeader
        title="Statutory filings"
        description="Generate IR8A, IR21 and GIRO files for an approved payroll run."
      />

      <div className="mb-6 rounded-card border border-amber-300 bg-amber-50 p-4">
        <p className="text-heading text-amber-900">Verify before production use</p>
        <p className="mt-1 text-meta text-amber-800">
          The CPF bands, IRAS field layouts and GIRO file structure used to generate these files come from a
          single effective-dated configuration table (<code className="tabular">statutory_config.py</code>) that is
          structurally correct demonstration data. Before any real submission, verify every value against the
          current CPF Board contribution table, IRAS e-filing specification and your receiving bank's GIRO file
          spec — do not send a generated file to IRAS or a bank without that check.
        </p>
      </div>

      <Section title="Select an approved run">
        <div className="card p-4">
          <Select
            label="Payroll run"
            placeholder={runsLoading ? 'Loading runs…' : 'Choose an approved or paid run'}
            value={selectedId}
            onChange={(event) => selectRun(event.target.value)}
            options={eligibleRuns.map((run) => ({
              value: run.id,
              label: `${formatPeriod(run.period_year, run.period_month)} — ${run.payroll_group_name ?? 'Unknown group'} (${run.status})`,
            }))}
            hint={
              runsError
                ? runsError
                : eligibleRuns.length === 0 && !runsLoading
                  ? 'No approved or paid runs yet — approve a run on the Payroll runs page first.'
                  : undefined
            }
          />
        </div>
      </Section>

      {selectedRun && (
        <Section
          title="Generate a file"
          description={`For ${formatPeriod(selectedRun.period_year, selectedRun.period_month)} — ${selectedRun.payroll_group_name ?? ''}`}
        >
          <div className="card grid gap-4 p-4 sm:grid-cols-3">
            {FILE_KINDS.map((item) => (
              <div key={item.kind} className="flex flex-col gap-2 rounded-card border border-stone-200 p-3">
                <p className="font-medium text-stone-800">{item.label.replace('Generate ', '')}</p>
                <p className="flex-1 text-meta text-stone-500">{item.description}</p>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={busyKind !== null}
                  onClick={() => handleGenerate(item.kind)}
                >
                  {busyKind === item.kind ? 'Generating…' : item.label}
                </button>
              </div>
            ))}
          </div>
          <div className="mt-3 max-w-xs">
            <TextInput
              label="Employee ID (IR21 only)"
              hint="Required only when the run has more than one cessating employee within the period."
              type="number"
              min={1}
              value={employeeIdOverride}
              onChange={(event) => setEmployeeIdOverride(event.target.value)}
            />
          </div>
        </Section>
      )}

      {selectedId && (
        <Section title="Generated files" description="Record count and hash total let you reconcile before sending a file onward.">
          <DataTable
            rows={files ?? []}
            columns={columns}
            rowKey={(row) => row.id}
            loading={filesLoading}
            error={filesError}
            onRetry={reloadFiles}
            emptyTitle="No files generated yet"
            emptyDescription="Generate an IR8A, IR21 or GIRO file above to see its history here."
          />
        </Section>
      )}
    </>
  )
}

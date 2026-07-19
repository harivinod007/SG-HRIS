import { useMemo, useState } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { DataState, TableSkeleton } from '@/components/States'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { useAction, useFetch, errorMessage } from '@/lib/useApi'
import { formatDate, formatNumber, humanise } from '@/lib/format'

interface StandardReportInfo {
  key: string
  name: string
  description: string
}

interface ReportResult {
  rows: Record<string, unknown>[]
  total: number
  truncated: boolean
}

type ReportRow = Record<string, unknown>

/**
 * Client-side grouping of the standard report keys into reading categories.
 *
 * The server decides *which* reports a role may see, so the gallery renders whatever the
 * API returns — this map only supplies a heading. A key that is not listed falls into the
 * "Other" group, so a newly seeded report can never blank or crash the page.
 */
const CATEGORY_BY_KEY: Record<string, string> = {
  headcount_by_department: 'People',
  headcount_movement: 'People',
  payroll_cost_summary: 'Payroll',
  cpf_contribution_summary: 'Payroll',
  leave_liability: 'Leave & Claims',
  claims_by_type: 'Leave & Claims',
  training_completion: 'Workforce',
  attendance_overtime_summary: 'Workforce',
}

/** Display order for the known categories; unknown groups are appended alphabetically. */
const CATEGORY_ORDER = ['People', 'Payroll', 'Leave & Claims', 'Workforce', 'Other']

const PAGE_SIZE = 25

/** Matches a bare ISO date or an ISO timestamp, used to decide whether to reformat a string. */
const ISO_DATE = /^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}|$)/

/** True when a column name reads like a date (`hire_date`, `created_at`). */
function looksLikeDateKey(key: string): boolean {
  return key.endsWith('_date') || key.endsWith('_at')
}

/**
 * Render one report cell from an untyped value.
 *
 * The JSON report response carries no column metadata, so every value arrives as `unknown`
 * and is narrowed here rather than trusted.
 *
 * Money in these reports comes back from the backend as a decimal **string** (e.g.
 * `"4250.00"`), NOT as integer cents like the rest of the product — so `formatMoney` must
 * never be applied to it, which would render S$42.50 for a S$4,250 figure. Numeric strings
 * are passed through verbatim and simply right-aligned with the `.tabular` column class.
 */
function renderCell(value: unknown, key: string): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'number') return formatNumber(value)
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'string') {
    if (value.trim() === '') return '—'
    if (looksLikeDateKey(key) || ISO_DATE.test(value)) return formatDate(value)
    return value
  }
  return String(value)
}

/**
 * Decide whether a derived column is numeric.
 *
 * Numeric columns are right-aligned and sorted numerically. A column qualifies only when
 * every populated value is a number or a numeric string, so an id-like text column with one
 * stray number is never mis-aligned.
 */
function isNumericColumn(rows: ReportRow[], key: string): boolean {
  let populated = 0
  for (const row of rows) {
    const value = row[key]
    if (value === null || value === undefined || value === '') continue
    if (typeof value === 'number') {
      populated += 1
      continue
    }
    if (typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value))) {
      populated += 1
      continue
    }
    return false
  }
  return populated > 0
}

export default function Reports() {
  const toast = useToast()
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [runExport, exporting] = useAction()

  const {
    data: catalogue,
    loading: catalogueLoading,
    error: catalogueError,
    reload: reloadCatalogue,
  } = useFetch<StandardReportInfo[]>('/api/reports/standard')

  const reports = useMemo(() => catalogue ?? [], [catalogue])
  const selected = reports.find((report) => report.key === selectedKey) ?? null

  const {
    data: result,
    loading: resultLoading,
    error: resultError,
    reload: reloadResult,
  } = useFetch<ReportResult>(
    selectedKey ? `/api/reports/standard/${selectedKey}?format=json` : null,
  )

  /** Group the returned reports by derived category, preserving the API's own ordering. */
  const groups = useMemo(() => {
    const buckets = new Map<string, StandardReportInfo[]>()
    for (const report of reports) {
      const category = CATEGORY_BY_KEY[report.key] ?? 'Other'
      const bucket = buckets.get(category)
      if (bucket) bucket.push(report)
      else buckets.set(category, [report])
    }
    return [...buckets.entries()].sort((left, right) => {
      const a = CATEGORY_ORDER.indexOf(left[0])
      const b = CATEGORY_ORDER.indexOf(right[0])
      if (a !== -1 && b !== -1) return a - b
      if (a !== -1) return -1
      if (b !== -1) return 1
      return left[0].localeCompare(right[0])
    })
  }, [reports])

  const rows = useMemo<ReportRow[]>(() => result?.rows ?? [], [result])

  /**
   * Stable row keys.
   *
   * Report rows have no id of their own, so each row object's position in the original
   * result is memoised once instead of being searched for on every render.
   */
  const rowIndex = useMemo(() => {
    const map = new Map<ReportRow, number>()
    rows.forEach((row, index) => map.set(row, index))
    return map
  }, [rows])

  /** Columns are derived from the union of row keys, in first-seen order. */
  const columns = useMemo<Column<ReportRow>[]>(() => {
    const keys: string[] = []
    const seen = new Set<string>()
    for (const row of rows) {
      for (const key of Object.keys(row)) {
        if (!seen.has(key)) {
          seen.add(key)
          keys.push(key)
        }
      }
    }

    return keys.map((key) => {
      const numeric = isNumericColumn(rows, key)
      return {
        key,
        header: humanise(key),
        align: numeric ? ('right' as const) : ('left' as const),
        className: numeric ? 'tabular' : undefined,
        render: (row: ReportRow) => renderCell(row[key], key),
        sortValue: (row: ReportRow) => {
          const value = row[key]
          if (value === null || value === undefined) return null
          if (typeof value === 'number') return value
          if (typeof value === 'string') {
            if (numeric && value.trim() !== '' && Number.isFinite(Number(value))) {
              return Number(value)
            }
            return value
          }
          return String(value)
        },
      }
    })
  }, [rows])

  /** Flatten a row into one searchable string so search covers every derived column. */
  const searchFields = useMemo(
    () => (row: ReportRow) =>
      Object.entries(row)
        .map(([key, value]) => renderCell(value, key))
        .join(' '),
    [],
  )

  const pagedRows = useMemo(
    () => rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE),
    [rows, page],
  )

  function openReport(key: string) {
    setSelectedKey(key)
    setPage(1)
  }

  function closeReport() {
    setSelectedKey(null)
    setPage(1)
  }

  /** Download the XLSX rendering of a report, surfacing the server's detail on 403/404. */
  async function handleExport(report: StandardReportInfo) {
    try {
      await runExport(() =>
        api.download(`/api/reports/standard/${report.key}`, `${report.key}.xlsx`, {
          format: 'xlsx',
        }),
      )
      toast.success(`${report.name} exported to Excel`)
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  if (selected) {
    return (
      <>
        <PageHeader
          title={selected.name}
          description={selected.description}
          breadcrumbs={[{ label: 'Reports', to: '/reports' }, { label: selected.name }]}
          actions={
            <>
              <button type="button" className="btn-secondary" onClick={closeReport}>
                Back to reports
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void handleExport(selected)}
                disabled={exporting}
              >
                {exporting ? 'Exporting…' : 'Export to Excel'}
              </button>
            </>
          }
        />

        {result?.truncated && (
          <div
            role="status"
            className="mb-4 rounded-md border border-amber-200 bg-amber-50 px-4 py-2.5 text-meta text-amber-800"
          >
            This report was truncated to the first 10,000 rows. Export to Excel for the
            complete data set.
          </div>
        )}

        <Section
          title="Results"
          description={
            result ? `${formatNumber(result.total)} row${result.total === 1 ? '' : 's'}` : undefined
          }
        >
          {/* DataTable owns its own loading / error / empty states — never wrap it in DataState. */}
          <DataTable
            rows={pagedRows}
            columns={columns}
            rowKey={(row) => rowIndex.get(row) ?? 0}
            loading={resultLoading}
            error={resultError}
            onRetry={reloadResult}
            searchable
            searchPlaceholder={`Search ${selected.name.toLowerCase()}…`}
            searchFields={searchFields}
            page={page}
            size={PAGE_SIZE}
            total={rows.length}
            onPageChange={setPage}
            emptyTitle="No rows returned"
            emptyDescription="This report ran successfully but matched no records."
            emptyAction={
              <button type="button" className="btn-secondary" onClick={closeReport}>
                Back to reports
              </button>
            }
          />
        </Section>
      </>
    )
  }

  return (
    <>
      <PageHeader
        title="Reports"
        description="Run a standard report, review the results and export them to Excel."
      />

      <DataState
        loading={catalogueLoading}
        error={catalogueError}
        isEmpty={reports.length === 0}
        onRetry={reloadCatalogue}
        emptyTitle="No reports available"
        emptyDescription="Your role does not have access to any standard reports."
        skeleton={
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, index) => (
              <div key={index} className="card p-4">
                <TableSkeleton rows={2} columns={1} />
              </div>
            ))}
          </div>
        }
      >
        <>
          {groups.map(([category, items]) => (
            <Section key={category} title={category}>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {items.map((report) => (
                  <div key={report.key} className="card flex flex-col p-4">
                    <p className="text-heading text-stone-900">{report.name}</p>
                    <p className="mt-1 flex-1 text-meta text-stone-500">{report.description}</p>
                    <div className="mt-4">
                      <button
                        type="button"
                        className="btn-primary"
                        onClick={() => openReport(report.key)}
                        aria-label={`Run report: ${report.name}`}
                      >
                        Run report
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </Section>
          ))}
        </>
      </DataState>
    </>
  )
}

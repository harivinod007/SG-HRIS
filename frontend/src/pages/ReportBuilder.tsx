import { useMemo, useState } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { Modal } from '@/components/Modal'
import { Select, TextInput } from '@/components/FormField'
import { DataState, TableSkeleton } from '@/components/States'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { useFetch, useAction, errorMessage } from '@/lib/useApi'
import { formatDate, formatNumber, humanise } from '@/lib/format'

interface FieldSchema {
  name: string
  label: string
  type: string
  selectable: boolean
  filterable: boolean
  operators: string[]
}

interface EntitySchema {
  key: string
  label: string
  fields: FieldSchema[]
}

interface ReportSchemaResponse {
  entities: EntitySchema[]
}

interface AdhocFilter {
  field: string
  operator: string
  value: string
}

interface SavedReport {
  id: string
  name: string
  entity: string
  fields: string[]
  filters: AdhocFilter[]
  group_by: string[]
  sort: string[]
}

interface ReportResult {
  rows: Record<string, unknown>[]
  total: number
  truncated: boolean
}

type ReportRow = Record<string, unknown>

const OPERATOR_LABELS: Record<string, string> = {
  eq: '=',
  ne: '≠',
  gt: '>',
  gte: '≥',
  lt: '<',
  lte: '≤',
  contains: 'contains',
  in: 'in',
  between: 'between',
  is_null: 'is null',
}

const SAVED_REPORTS_KEY = 'src_hris_saved_reports'

const ISO_DATE = /^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}|$)/

function looksLikeDateKey(key: string): boolean {
  return key.endsWith('_date') || key.endsWith('_at')
}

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

function loadSavedReports(): SavedReport[] {
  try {
    const raw = localStorage.getItem(SAVED_REPORTS_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw) as SavedReport[]
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveReports(reports: SavedReport[]): void {
  localStorage.setItem(SAVED_REPORTS_KEY, JSON.stringify(reports))
}

function generateId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`
}

export default function ReportBuilder() {
  const toast = useToast()

  const [entity, setEntity] = useState('')
  const [fields, setFields] = useState<string[]>([])
  const [groupBy, setGroupBy] = useState<string[]>([])
  const [sort, setSort] = useState('')
  const [filters, setFilters] = useState<AdhocFilter[]>([])
  const [result, setResult] = useState<ReportResult | null>(null)
  const [resultLoading, setResultLoading] = useState(false)
  const [resultError, setResultError] = useState<string | null>(null)
  const [runAction, busy] = useAction()

  const [saveOpen, setSaveOpen] = useState(false)
  const [saveName, setSaveName] = useState('')
  const [savedReports, setSavedReports] = useState<SavedReport[]>(loadSavedReports)
  const [loadOpen, setLoadOpen] = useState(false)

  const { data: schema, loading, error, reload } = useFetch<ReportSchemaResponse>('/api/reports/schema')

  const entities = useMemo(() => schema?.entities ?? [], [schema])
  const selectedEntity = useMemo(
    () => entities.find((e) => e.key === entity),
    [entities, entity],
  )
  const selectableFields = useMemo(
    () => (selectedEntity?.fields ?? []).filter((field) => field.selectable),
    [selectedEntity],
  )
  const filterableFields = useMemo(
    () => (selectedEntity?.fields ?? []).filter((field) => field.filterable),
    [selectedEntity],
  )

  function resetForm() {
    setEntity('')
    setFields([])
    setGroupBy([])
    setSort('')
    setFilters([])
    setResult(null)
    setResultError(null)
  }

  function buildPayload() {
    return {
      entity,
      fields,
      filters: filters.map((filter) => ({
        field: filter.field,
        operator: filter.operator,
        value: filter.value,
      })),
      group_by: groupBy.length > 0 ? groupBy : null,
      sort: sort
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
    }
  }

  async function runReport() {
    if (!entity) {
      toast.error('Select an entity first.')
      return
    }
    setResultLoading(true)
    setResultError(null)
    try {
      const data = await runAction(() => api.post<ReportResult>('/api/reports/adhoc', buildPayload()))
      setResult(data)
    } catch (caught) {
      setResultError(errorMessage(caught))
      toast.error(errorMessage(caught))
    } finally {
      setResultLoading(false)
    }
  }

  async function exportReport() {
    if (!entity) {
      toast.error('Select an entity first.')
      return
    }
    try {
      await runAction(() =>
        api.downloadPost('/api/reports/adhoc', `${entity}_report.xlsx`, buildPayload(), {
          format: 'xlsx',
        }),
      )
      toast.success('Report exported to Excel.')
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  function addFilter() {
    const first = filterableFields[0]
    setFilters((current) => [
      ...current,
      {
        field: first?.name ?? '',
        operator: first?.operators[0] ?? 'eq',
        value: '',
      },
    ])
  }

  function updateFilter(index: number, patch: Partial<AdhocFilter>) {
    setFilters((current) =>
      current.map((filter, i) => (i === index ? { ...filter, ...patch } : filter)),
    )
  }

  function removeFilter(index: number) {
    setFilters((current) => current.filter((_, i) => i !== index))
  }

  function saveCurrentReport() {
    if (!saveName.trim()) return
    if (!entity) {
      toast.error('Select an entity before saving.')
      return
    }
    const report: SavedReport = {
      id: generateId(),
      name: saveName.trim(),
      entity,
      fields,
      filters,
      group_by: groupBy,
      sort: sort
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
    }
    const next = [...savedReports, report]
    setSavedReports(next)
    saveReports(next)
    setSaveOpen(false)
    setSaveName('')
    toast.success('Report saved.')
  }

  function loadReport(report: SavedReport) {
    setEntity(report.entity)
    setFields(report.fields)
    setGroupBy(report.group_by)
    setSort(report.sort.join(', '))
    setFilters(report.filters)
    setResult(null)
    setResultError(null)
    setLoadOpen(false)
  }

  function deleteSavedReport(id: string) {
    const next = savedReports.filter((report) => report.id !== id)
    setSavedReports(next)
    saveReports(next)
  }

  const rows = useMemo<ReportRow[]>(() => result?.rows ?? [], [result])
  const rowIndex = useMemo(() => {
    const map = new Map<ReportRow, number>()
    rows.forEach((row, index) => map.set(row, index))
    return map
  }, [rows])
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

  const searchFields = useMemo(
    () => (row: ReportRow) =>
      Object.entries(row)
        .map(([key, value]) => renderCell(value, key))
        .join(' '),
    [],
  )

  return (
    <>
      <PageHeader
        title="Report builder"
        description="Build ad-hoc reports from the whitelisted data registry and export them to Excel."
        actions={
          <>
            <button type="button" className="btn-secondary" onClick={() => setLoadOpen(true)}>
              Load saved
            </button>
            <button type="button" className="btn-secondary" onClick={resetForm}>
              Clear
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void exportReport()}
              disabled={busy || !entity}
            >
              Export Excel
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={() => void runReport()}
              disabled={busy || !entity}
            >
              {busy ? 'Running…' : 'Run report'}
            </button>
          </>
        }
      />

      <DataState
        loading={loading}
        error={error}
        isEmpty={entities.length === 0}
        onRetry={reload}
        emptyTitle="No report entities"
        emptyDescription="Your role does not have access to the report builder."
        skeleton={<TableSkeleton rows={6} columns={4} />}
      >
        <div className="grid gap-6 lg:grid-cols-[20rem_1fr]">
          <div className="space-y-5">
            <div className="card p-4">
              <h2 className="text-heading text-stone-900">Query</h2>
              <div className="mt-4 space-y-4">
                <Select
                  label="Entity"
                  value={entity}
                  onChange={(event) => {
                    setEntity(event.target.value)
                    setFields([])
                    setGroupBy([])
                    setFilters([])
                  }}
                  placeholder="Choose entity"
                  options={entities.map((e) => ({ value: e.key, label: e.label }))}
                />

                {selectedEntity && (
                  <>
                    <div>
                      <p className="mb-1.5 text-meta font-semibold text-stone-700">Fields</p>
                      <div className="max-h-48 overflow-y-auto rounded-card border border-stone-200 p-2">
                        {selectableFields.length === 0 ? (
                          <p className="text-meta text-stone-400">No selectable fields</p>
                        ) : (
                          selectableFields.map((field) => (
                            <label
                              key={field.name}
                              className="flex items-center gap-2 py-1 text-meta text-stone-700"
                            >
                              <input
                                type="checkbox"
                                checked={fields.includes(field.name)}
                                onChange={(event) => {
                                  setFields((current) =>
                                    event.target.checked
                                      ? [...current, field.name]
                                      : current.filter((name) => name !== field.name),
                                  )
                                }}
                                className="h-4 w-4 rounded border-stone-300 text-brand-500 focus:ring-brand-500/40"
                              />
                              {field.label}
                            </label>
                          ))
                        )}
                      </div>
                    </div>

                    <div>
                      <p className="mb-1.5 text-meta font-semibold text-stone-700">Group by</p>
                      <div className="max-h-32 overflow-y-auto rounded-card border border-stone-200 p-2">
                        {selectableFields.length === 0 ? (
                          <p className="text-meta text-stone-400">No groupable fields</p>
                        ) : (
                          selectableFields.map((field) => (
                            <label
                              key={field.name}
                              className="flex items-center gap-2 py-1 text-meta text-stone-700"
                            >
                              <input
                                type="checkbox"
                                checked={groupBy.includes(field.name)}
                                onChange={(event) => {
                                  setGroupBy((current) =>
                                    event.target.checked
                                      ? [...current, field.name]
                                      : current.filter((name) => name !== field.name),
                                  )
                                }}
                                className="h-4 w-4 rounded border-stone-300 text-brand-500 focus:ring-brand-500/40"
                              />
                              {field.label}
                            </label>
                          ))
                        )}
                      </div>
                    </div>

                    <TextInput
                      label="Sort"
                      hint="Comma-separated field names. Prefix with - for descending."
                      value={sort}
                      onChange={(event) => setSort(event.target.value)}
                      placeholder="e.g. -created_at"
                    />

                    <div>
                      <div className="mb-1.5 flex items-center justify-between">
                        <p className="text-meta font-semibold text-stone-700">Filters</p>
                        <button
                          type="button"
                          className="text-meta font-semibold text-brand-700 hover:text-brand-800"
                          onClick={addFilter}
                          disabled={filterableFields.length === 0}
                        >
                          Add filter
                        </button>
                      </div>
                      <div className="space-y-2">
                        {filters.map((filter, index) => {
                          const field = filterableFields.find((f) => f.name === filter.field)
                          return (
                            <div
                              key={index}
                              className="rounded-card border border-stone-200 bg-stone-50/60 p-2"
                            >
                              <div className="grid grid-cols-[1fr_auto] gap-2">
                                <select
                                  value={filter.field}
                                  onChange={(event) =>
                                    updateFilter(index, {
                                      field: event.target.value,
                                      operator:
                                        filterableFields.find((f) => f.name === event.target.value)
                                          ?.operators[0] ?? 'eq',
                                    })
                                  }
                                  className="input text-meta"
                                >
                                  {filterableFields.map((f) => (
                                    <option key={f.name} value={f.name}>
                                      {f.label}
                                    </option>
                                  ))}
                                </select>
                                <button
                                  type="button"
                                  className="text-meta text-red-600 hover:text-red-700"
                                  onClick={() => removeFilter(index)}
                                >
                                  Remove
                                </button>
                              </div>
                              <div className="mt-2 grid grid-cols-2 gap-2">
                                <select
                                  value={filter.operator}
                                  onChange={(event) =>
                                    updateFilter(index, { operator: event.target.value })
                                  }
                                  className="input text-meta"
                                >
                                  {(field?.operators ?? ['eq']).map((operator) => (
                                    <option key={operator} value={operator}>
                                      {OPERATOR_LABELS[operator] ?? operator}
                                    </option>
                                  ))}
                                </select>
                                {filter.operator !== 'is_null' && (
                                  <input
                                    type="text"
                                    value={filter.value}
                                    onChange={(event) =>
                                      updateFilter(index, { value: event.target.value })
                                    }
                                    placeholder="Value"
                                    className="input text-meta"
                                  />
                                )}
                              </div>
                            </div>
                          )
                        })}
                        {filters.length === 0 && (
                          <p className="text-meta text-stone-400">No filters applied</p>
                        )}
                      </div>
                    </div>
                  </>
                )}

                <div className="flex gap-2 pt-2">
                  <button
                    type="button"
                    className="btn-secondary flex-1"
                    onClick={() => setSaveOpen(true)}
                    disabled={!entity}
                  >
                    Save
                  </button>
                  <button
                    type="button"
                    className="btn-primary flex-1"
                    onClick={() => void runReport()}
                    disabled={busy || !entity}
                  >
                    {busy ? 'Running…' : 'Run'}
                  </button>
                </div>
              </div>
            </div>
          </div>

          <Section
            title="Results"
            description={
              result
                ? `${formatNumber(result.total)} row${result.total === 1 ? '' : 's'}${result.truncated ? ' (truncated)' : ''}`
                : 'Run a query to see results'
            }
          >
            <DataTable
              rows={rows}
              columns={columns}
              rowKey={(row: ReportRow) => rowIndex.get(row) ?? 0}
              loading={resultLoading}
              error={resultError}
              onRetry={runReport}
              searchable
              searchPlaceholder="Search results…"
              searchFields={searchFields}
              emptyTitle="No rows returned"
              emptyDescription="This query ran successfully but matched no records."
            />
          </Section>
        </div>
      </DataState>

      <Modal
        open={saveOpen}
        onClose={() => setSaveOpen(false)}
        title="Save report"
        description="Store this query in your browser for quick reuse."
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setSaveOpen(false)}>
              Cancel
            </button>
            <button type="button" className="btn-primary" onClick={saveCurrentReport}>
              Save
            </button>
          </>
        }
      >
        <TextInput
          label="Report name"
          value={saveName}
          onChange={(event) => setSaveName(event.target.value)}
          placeholder="e.g. Active employees by department"
        />
      </Modal>

      <Modal
        open={loadOpen}
        onClose={() => setLoadOpen(false)}
        title="Load saved report"
        size="md"
      >
        <div className="space-y-2">
          {savedReports.length === 0 ? (
            <p className="text-meta text-stone-500">No saved reports yet.</p>
          ) : (
            savedReports.map((report) => (
              <div
                key={report.id}
                className="flex items-center justify-between rounded-card border border-stone-200 p-3"
              >
                <div>
                  <p className="text-body font-medium text-stone-800">{report.name}</p>
                  <p className="text-micro text-stone-500">
                    {entities.find((e) => e.key === report.entity)?.label ?? report.entity} ·{' '}
                    {report.fields.length} field{report.fields.length === 1 ? '' : 's'}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    className="text-meta font-semibold text-brand-700 hover:text-brand-800"
                    onClick={() => loadReport(report)}
                  >
                    Load
                  </button>
                  <button
                    type="button"
                    className="text-meta text-red-600 hover:text-red-700"
                    onClick={() => deleteSavedReport(report.id)}
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </Modal>
    </>
  )
}

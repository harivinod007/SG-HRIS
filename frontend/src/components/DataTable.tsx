import { useMemo, useState } from 'react'
import type { ReactNode } from 'react'

import { DataState, TableSkeleton } from './States'

export interface Column<T> {
  /** Stable key, also used as the sort key when `sortable` is set. */
  key: string
  header: ReactNode
  /** Render the cell. Receives the row and its index. */
  render: (row: T, index: number) => ReactNode
  /** Value used for client-side sorting. Omit to make the column unsortable. */
  sortValue?: (row: T) => string | number | null | undefined
  align?: 'left' | 'right' | 'center'
  className?: string
  /** Hide below the `md` breakpoint to keep narrow screens readable. */
  hideOnMobile?: boolean
}

type SortDirection = 'asc' | 'desc'

/**
 * The standard table.
 *
 * Sorting and search are client-side over the rows given. Server-side pagination is
 * handled by the caller (which passes a page of rows plus the pagination props), so this
 * component never has to know about the API.
 */
export function DataTable<T>({
  rows,
  columns,
  rowKey,
  loading = false,
  error = null,
  onRetry,
  onRowClick,
  emptyTitle = 'No records found',
  emptyDescription,
  emptyAction,
  searchable = false,
  searchPlaceholder = 'Search…',
  searchFields,
  toolbar,
  page,
  size,
  total,
  onPageChange,
}: {
  rows: T[]
  columns: Column<T>[]
  rowKey: (row: T) => string | number
  loading?: boolean
  error?: string | null
  onRetry?: () => void
  onRowClick?: (row: T) => void
  emptyTitle?: string
  emptyDescription?: string
  emptyAction?: ReactNode
  searchable?: boolean
  searchPlaceholder?: string
  searchFields?: (row: T) => string
  toolbar?: ReactNode
  page?: number
  size?: number
  total?: number
  onPageChange?: (page: number) => void
}) {
  const [query, setQuery] = useState('')
  const [sortKey, setSortKey] = useState<string | null>(null)
  const [direction, setDirection] = useState<SortDirection>('asc')

  const visible = useMemo(() => {
    let result = rows

    if (searchable && query.trim() && searchFields) {
      const needle = query.trim().toLowerCase()
      result = result.filter((row) => searchFields(row).toLowerCase().includes(needle))
    }

    const column = columns.find((candidate) => candidate.key === sortKey)
    if (column?.sortValue) {
      const factor = direction === 'asc' ? 1 : -1
      result = [...result].sort((left, right) => {
        const a = column.sortValue!(left)
        const b = column.sortValue!(right)
        // Nulls sort last regardless of direction — an empty cell is never "the biggest".
        if (a === null || a === undefined) return 1
        if (b === null || b === undefined) return -1
        if (typeof a === 'number' && typeof b === 'number') return (a - b) * factor
        return String(a).localeCompare(String(b), 'en-SG') * factor
      })
    }

    return result
  }, [rows, query, searchable, searchFields, columns, sortKey, direction])

  function toggleSort(column: Column<T>) {
    if (!column.sortValue) return
    if (sortKey === column.key) {
      setDirection((current) => (current === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortKey(column.key)
      setDirection('asc')
    }
  }

  const totalPages = size && total ? Math.max(1, Math.ceil(total / size)) : 1
  const showPagination = Boolean(onPageChange && page && size && total && total > size)

  return (
    <div className="card overflow-hidden">
      {(searchable || toolbar) && (
        <div className="flex flex-wrap items-center gap-2 border-b border-stone-200 bg-stone-50/60 px-3 py-2.5">
          {searchable && (
            <div className="relative min-w-[12rem] flex-1">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                aria-hidden="true"
                className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400"
              >
                <path
                  d="m21 21-4.3-4.3M11 19a8 8 0 1 1 0-16 8 8 0 0 1 0 16Z"
                  stroke="currentColor"
                  strokeWidth="1.6"
                  strokeLinecap="round"
                />
              </svg>
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder={searchPlaceholder}
                aria-label={searchPlaceholder}
                className="input py-1.5 pl-8 text-meta"
              />
            </div>
          )}
          {toolbar}
        </div>
      )}

      <DataState
        loading={loading}
        error={error}
        isEmpty={visible.length === 0}
        onRetry={onRetry}
        emptyTitle={query.trim() ? 'No matches' : emptyTitle}
        emptyDescription={
          query.trim() ? `Nothing matches “${query.trim()}”.` : emptyDescription
        }
        emptyAction={query.trim() ? undefined : emptyAction}
        skeleton={<TableSkeleton columns={Math.min(columns.length, 6)} />}
      >
        <div className="overflow-x-auto">
          <table className="w-full border-collapse">
            <thead className="border-b border-stone-200 bg-stone-50/60">
              <tr>
                {columns.map((column) => {
                  const active = sortKey === column.key
                  return (
                    <th
                      key={column.key}
                      scope="col"
                      className={`th ${column.align === 'right' ? 'text-right' : column.align === 'center' ? 'text-center' : ''} ${column.hideOnMobile ? 'hidden md:table-cell' : ''}`}
                      aria-sort={
                        active ? (direction === 'asc' ? 'ascending' : 'descending') : undefined
                      }
                    >
                      {column.sortValue ? (
                        <button
                          type="button"
                          onClick={() => toggleSort(column)}
                          className="inline-flex items-center gap-1 uppercase hover:text-stone-800"
                        >
                          {column.header}
                          <span
                            aria-hidden="true"
                            className={active ? 'text-brand-500' : 'text-stone-300'}
                          >
                            {active && direction === 'desc' ? '▾' : '▴'}
                          </span>
                        </button>
                      ) : (
                        column.header
                      )}
                    </th>
                  )
                })}
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100">
              {visible.map((row, index) => (
                <tr
                  key={rowKey(row)}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  tabIndex={onRowClick ? 0 : undefined}
                  onKeyDown={
                    onRowClick
                      ? (event) => {
                          if (event.key === 'Enter') onRowClick(row)
                        }
                      : undefined
                  }
                  className={
                    onRowClick
                      ? 'cursor-pointer transition-colors hover:bg-brand-50/40 focus:bg-brand-50/40 focus:outline-none'
                      : ''
                  }
                >
                  {columns.map((column) => (
                    <td
                      key={column.key}
                      className={`td ${column.align === 'right' ? 'text-right' : column.align === 'center' ? 'text-center' : ''} ${column.hideOnMobile ? 'hidden md:table-cell' : ''} ${column.className ?? ''}`}
                    >
                      {column.render(row, index)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DataState>

      {showPagination && (
        <div className="flex items-center justify-between gap-3 border-t border-stone-200 bg-stone-50/60 px-4 py-2.5">
          <p className="tabular text-meta text-stone-500">
            Showing {(page! - 1) * size! + 1}–{Math.min(page! * size!, total!)} of {total}
          </p>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              className="btn-secondary px-2.5 py-1"
              disabled={page! <= 1}
              onClick={() => onPageChange!(page! - 1)}
            >
              Previous
            </button>
            <span className="tabular px-1 text-meta text-stone-500">
              {page} / {totalPages}
            </span>
            <button
              type="button"
              className="btn-secondary px-2.5 py-1"
              disabled={page! >= totalPages}
              onClick={() => onPageChange!(page! + 1)}
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

/** An avatar built from a person's initials, used in roster and people tables. */
export function Avatar({ name, className = '' }: { name: string; className?: string }) {
  const letters = name
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase()

  return (
    <span
      aria-hidden="true"
      className={`inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand-50 text-micro font-bold text-brand-700 ring-1 ring-inset ring-brand-100 ${className}`}
    >
      {letters || '?'}
    </span>
  )
}

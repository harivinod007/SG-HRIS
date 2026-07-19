import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { PageHeader } from '@/components/PageHeader'
import { DataState } from '@/components/States'
import { Badge, StatusBadge } from '@/components/Badge'
import type { Tone } from '@/components/Badge'
import { useFetch } from '@/lib/useApi'

interface OrgChartNode {
  id: number
  staff_no: string
  full_name: string
  job_title: string
  department_name: string | null
  status: string
  reports: OrgChartNode[]
}

const DEPARTMENT_TONES: Tone[] = ['brand', 'info', 'success', 'warning', 'danger', 'neutral']

function departmentTone(name: string | null): Tone {
  if (!name) return 'neutral'
  let hash = 0
  for (let i = 0; i < name.length; i += 1) hash = (hash * 31 + name.charCodeAt(i)) % 997
  return DEPARTMENT_TONES[hash % DEPARTMENT_TONES.length]
}

function countNodes(nodes: OrgChartNode[]): number {
  return nodes.reduce((sum, node) => sum + 1 + countNodes(node.reports), 0)
}

function collectIds(nodes: OrgChartNode[], ids: Set<number>): Set<number> {
  for (const node of nodes) {
    ids.add(node.id)
    collectIds(node.reports, ids)
  }
  return ids
}

function TreeNode({
  node,
  depth,
  expanded,
  onToggle,
  onSelect,
}: {
  node: OrgChartNode
  depth: number
  expanded: Set<number>
  onToggle: (id: number) => void
  onSelect: (id: number) => void
}) {
  const hasReports = node.reports.length > 0
  const isOpen = expanded.has(node.id)
  const indent = Math.min(depth, 8) * 16

  return (
    <li>
      <div
        className="flex items-center gap-2 py-1.5"
        style={{ paddingLeft: indent }}
      >
        {hasReports ? (
          <button
            type="button"
            onClick={() => onToggle(node.id)}
            aria-label={isOpen ? `Collapse ${node.full_name}'s reports` : `Expand ${node.full_name}'s reports`}
            aria-expanded={isOpen}
            className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-stone-400 hover:bg-stone-100 hover:text-stone-700"
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              className={`h-3.5 w-3.5 transition-transform ${isOpen ? 'rotate-90' : ''}`}
              aria-hidden="true"
            >
              <path d="m9 6 6 6-6 6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        ) : (
          <span className="h-6 w-6 shrink-0" aria-hidden="true" />
        )}

        <button
          type="button"
          onClick={() => onSelect(node.id)}
          className="card flex min-w-0 flex-1 items-center gap-2.5 px-3 py-2 text-left transition-colors hover:border-stone-300 hover:bg-stone-50/60"
        >
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center gap-1.5">
              <span className="truncate text-meta font-semibold text-stone-800">{node.full_name}</span>
              <StatusBadge status={node.status} />
            </span>
            <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-micro text-stone-500">
              <span className="truncate">{node.job_title}</span>
              {node.department_name && <Badge tone={departmentTone(node.department_name)}>{node.department_name}</Badge>}
            </span>
          </span>
          {hasReports && (
            <span className="tabular shrink-0 text-micro text-stone-400">
              {node.reports.length} report{node.reports.length === 1 ? '' : 's'}
            </span>
          )}
        </button>
      </div>

      {hasReports && isOpen && (
        <ul>
          {node.reports.map((child) => (
            <TreeNode key={child.id} node={child} depth={depth + 1} expanded={expanded} onToggle={onToggle} onSelect={onSelect} />
          ))}
        </ul>
      )}
    </li>
  )
}

export default function OrgChart() {
  const navigate = useNavigate()
  const { data, loading, error, reload } = useFetch<OrgChartNode[]>('/api/employees/org-chart')
  const nodes = data ?? []
  const total = useMemo(() => countNodes(nodes), [nodes])

  const [expanded, setExpanded] = useState<Set<number>>(() => new Set())

  function toggle(id: number) {
    setExpanded((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  function expandAll() {
    setExpanded(collectIds(nodes, new Set()))
  }

  function collapseAll() {
    setExpanded(new Set())
  }

  return (
    <>
      <PageHeader
        title="Organisation chart"
        description={`${total} ${total === 1 ? 'person' : 'people'} across the Society's reporting lines.`}
        actions={
          <div className="flex gap-2">
            <button type="button" className="btn-secondary" onClick={expandAll}>
              Expand all
            </button>
            <button type="button" className="btn-secondary" onClick={collapseAll}>
              Collapse all
            </button>
          </div>
        }
      />

      <div className="card overflow-x-hidden p-3">
        <DataState
          loading={loading}
          error={error}
          isEmpty={nodes.length === 0}
          onRetry={reload}
          emptyTitle="No org chart yet"
          emptyDescription="No employees are linked into a reporting hierarchy."
        >
          <ul>
            {nodes.map((node) => (
              <TreeNode
                key={node.id}
                node={node}
                depth={0}
                expanded={expanded}
                onToggle={toggle}
                onSelect={(id) => navigate(`/employees/${id}`)}
              />
            ))}
          </ul>
        </DataState>
      </div>
    </>
  )
}

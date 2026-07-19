import type { ReactNode } from 'react'

export interface TabItem {
  key: string
  label: string
  badge?: ReactNode
}

/** An underlined tab strip, used on detail pages and split views. */
export function Tabs({
  tabs,
  active,
  onChange,
}: {
  tabs: TabItem[]
  active: string
  onChange: (key: string) => void
}) {
  return (
    <div className="border-b border-stone-200" role="tablist">
      <div className="-mb-px flex gap-1 overflow-x-auto">
        {tabs.map((tab) => {
          const selected = tab.key === active
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => onChange(tab.key)}
              className={`flex shrink-0 items-center gap-1.5 whitespace-nowrap border-b-2 px-3.5 py-2.5 text-meta font-semibold transition-colors ${
                selected
                  ? 'border-brand-500 text-brand-700'
                  : 'border-transparent text-stone-500 hover:border-stone-300 hover:text-stone-800'
              }`}
            >
              {tab.label}
              {tab.badge !== undefined && (
                <span
                  className={`tabular rounded-full px-1.5 py-0.5 text-micro font-bold ${
                    selected ? 'bg-brand-100 text-brand-700' : 'bg-stone-100 text-stone-600'
                  }`}
                >
                  {tab.badge}
                </span>
              )}
            </button>
          )
        })}
      </div>
    </div>
  )
}

/** A segmented control for compact binary or ternary switches. */
export function SegmentedControl({
  options,
  value,
  onChange,
}: {
  options: { value: string; label: string }[]
  value: string
  onChange: (value: string) => void
}) {
  return (
    <div className="inline-flex rounded-lg border border-stone-300 bg-stone-50 p-0.5">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          onClick={() => onChange(option.value)}
          aria-pressed={value === option.value}
          className={`rounded-md px-2.5 py-1 text-meta font-semibold transition-colors ${
            value === option.value
              ? 'bg-surface text-stone-900 shadow-card'
              : 'text-stone-500 hover:text-stone-800'
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

/**
 * A horizontal workflow stepper.
 *
 * Used for review states, requisition approval chains and payroll run status. Steps behind
 * the current one read as complete; steps ahead read as pending. Illegal transitions are
 * never rendered as actions — the caller only offers the legal next step.
 */
export function Stepper({
  steps,
  currentIndex,
}: {
  steps: string[]
  currentIndex: number
}) {
  return (
    <ol className="flex flex-wrap items-center gap-1.5" aria-label="Workflow progress">
      {steps.map((step, index) => {
        const done = index < currentIndex
        const current = index === currentIndex
        return (
          <li key={step} className="flex items-center gap-1.5">
            <div
              className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-micro font-semibold uppercase ring-1 ring-inset ${
                current
                  ? 'bg-brand-50 text-brand-700 ring-brand-200'
                  : done
                    ? 'bg-emerald-50 text-emerald-700 ring-emerald-200'
                    : 'bg-stone-50 text-stone-400 ring-stone-200'
              }`}
              aria-current={current ? 'step' : undefined}
            >
              {done && (
                <svg viewBox="0 0 24 24" fill="none" className="h-3 w-3" aria-hidden="true">
                  <path d="m5 13 4 4L19 7" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              )}
              {step}
            </div>
            {index < steps.length - 1 && (
              <span aria-hidden="true" className="text-stone-300">
                →
              </span>
            )}
          </li>
        )
      })}
    </ol>
  )
}

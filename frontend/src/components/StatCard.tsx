import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

import type { Tone } from './Badge'

const ACCENT: Record<Tone, string> = {
  neutral: 'text-stone-500',
  success: 'text-emerald-600',
  warning: 'text-amber-600',
  danger: 'text-red-600',
  info: 'text-sky-600',
  brand: 'text-brand-600',
}

/**
 * A single headline figure.
 *
 * The value uses tabular numerals and a tight display size so a row of tiles reads as one
 * aligned set rather than five differently-sized numbers.
 */
export function StatCard({
  label,
  value,
  hint,
  tone = 'neutral',
  icon,
  to,
}: {
  label: string
  value: ReactNode
  hint?: string
  tone?: Tone
  icon?: ReactNode
  to?: string
}) {
  const body = (
    <>
      <div className="flex items-start justify-between gap-2">
        <p className="label-micro">{label}</p>
        {icon && <span className={`shrink-0 ${ACCENT[tone]}`}>{icon}</span>}
      </div>
      <p className="tabular mt-2 text-display text-stone-900">{value}</p>
      {hint && <p className={`mt-1 text-meta ${ACCENT[tone]}`}>{hint}</p>}
    </>
  )

  if (to) {
    return (
      <Link
        to={to}
        className="card block p-4 transition-colors hover:border-stone-300 hover:bg-stone-50/60"
      >
        {body}
      </Link>
    )
  }

  return <div className="card p-4">{body}</div>
}

/**
 * A labelled horizontal bar, used for department headcounts and rating distributions.
 * Deliberately CSS-only — a charting library would add build weight for one bar shape.
 */
export function BarRow({
  label,
  value,
  max,
  display,
  tone = 'brand',
}: {
  label: string
  value: number
  max: number
  display?: string
  tone?: Tone
}) {
  const fill: Record<Tone, string> = {
    neutral: 'bg-stone-400',
    success: 'bg-emerald-500',
    warning: 'bg-amber-500',
    danger: 'bg-red-500',
    info: 'bg-sky-500',
    brand: 'bg-brand-500',
  }
  const pct = max > 0 ? Math.max(2, Math.round((value / max) * 100)) : 0

  return (
    <div className="flex items-center gap-3 py-1.5">
      <span className="w-40 shrink-0 truncate text-meta text-stone-600" title={label}>
        {label}
      </span>
      <div
        className="h-2 flex-1 overflow-hidden rounded-full bg-stone-100"
        role="img"
        aria-label={`${label}: ${display ?? value}`}
      >
        <div className={`h-full rounded-full ${fill[tone]}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="tabular w-14 shrink-0 text-right text-meta font-semibold text-stone-800">
        {display ?? value}
      </span>
    </div>
  )
}

/** A compact label/value pair for detail panels. */
export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="label-micro">{label}</dt>
      <dd className="mt-1 truncate text-body text-stone-800">{children}</dd>
    </div>
  )
}

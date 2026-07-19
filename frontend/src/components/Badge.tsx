import type { ReactNode } from 'react'

import { humanise } from '@/lib/format'

export type Tone = 'neutral' | 'success' | 'warning' | 'danger' | 'info' | 'brand'

const TONE_CLASSES: Record<Tone, string> = {
  neutral: 'bg-stone-100 text-stone-700 ring-stone-200',
  success: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  warning: 'bg-amber-50 text-amber-800 ring-amber-200',
  danger: 'bg-red-50 text-red-700 ring-red-200',
  info: 'bg-sky-50 text-sky-700 ring-sky-200',
  brand: 'bg-brand-50 text-brand-700 ring-brand-200',
}

/**
 * Map a domain status token to a tone, so a status pill means the same thing on every
 * page. Anything unmapped falls back to neutral rather than inventing a colour.
 */
const STATUS_TONES: Record<string, Tone> = {
  // Generic approval flow
  PENDING: 'warning',
  APPROVED: 'success',
  REJECTED: 'danger',
  CANCELLED: 'neutral',
  // Employees
  ACTIVE: 'success',
  PROBATION: 'info',
  NOTICE: 'warning',
  INACTIVE: 'neutral',
  // Payroll
  DRAFT: 'neutral',
  CALCULATED: 'info',
  PAID: 'success',
  // Lifecycle / tasks
  OPEN: 'info',
  IN_PROGRESS: 'info',
  COMPLETED: 'success',
  DONE: 'success',
  BLOCKED: 'danger',
  // Assets
  AVAILABLE: 'success',
  ISSUED: 'info',
  RETIRED: 'neutral',
  LOST: 'danger',
  // Recruitment
  RAISED: 'neutral',
  MANAGER_APPROVED: 'info',
  HR_APPROVED: 'info',
  PUBLISHED: 'success',
  CLOSED: 'neutral',
  APPLIED: 'neutral',
  SHORTLISTED: 'info',
  INTERVIEW: 'info',
  OFFER: 'warning',
  HIRED: 'success',
  SENT: 'info',
  ACCEPTED: 'success',
  DECLINED: 'danger',
  WITHDRAWN: 'neutral',
  // Performance
  SELF_ASSESSED: 'info',
  MANAGER_REVIEWED: 'info',
  CALIBRATED: 'warning',
  FINALISED: 'success',
  // Training
  ENROLLED: 'info',
  FAILED: 'danger',
}

/** Return the agreed tone for a domain status token. */
export function toneForStatus(status: string | null | undefined): Tone {
  if (!status) return 'neutral'
  return STATUS_TONES[status.toUpperCase()] ?? 'neutral'
}

export function Badge({
  children,
  tone = 'neutral',
  className = '',
}: {
  children: ReactNode
  tone?: Tone
  className?: string
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-micro font-semibold uppercase ring-1 ring-inset ${TONE_CLASSES[tone]} ${className}`}
    >
      {children}
    </span>
  )
}

/** A badge whose tone is derived from a domain status token. */
export function StatusBadge({ status }: { status: string | null | undefined }) {
  if (!status) return <span className="text-stone-400">—</span>
  return <Badge tone={toneForStatus(status)}>{humanise(status)}</Badge>
}

/** A small coloured dot, for legends and inline status markers. */
export function Dot({ tone = 'neutral' }: { tone?: Tone }) {
  const colour: Record<Tone, string> = {
    neutral: 'bg-stone-400',
    success: 'bg-emerald-500',
    warning: 'bg-amber-500',
    danger: 'bg-red-500',
    info: 'bg-sky-500',
    brand: 'bg-brand-500',
  }
  return <span className={`inline-block h-1.5 w-1.5 rounded-full ${colour[tone]}`} />
}

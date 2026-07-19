/**
 * Display formatting helpers.
 *
 * This is the ONLY place integer cents become a display string. Components never divide
 * by 100 inline — see docs/CONTRACT.md §4.
 */

const sgd = new Intl.NumberFormat('en-SG', {
  style: 'currency',
  currency: 'SGD',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

const sgdCompact = new Intl.NumberFormat('en-SG', {
  style: 'currency',
  currency: 'SGD',
  notation: 'compact',
  maximumFractionDigits: 1,
})

const plainNumber = new Intl.NumberFormat('en-SG')

/** Format integer cents as a Singapore dollar string, e.g. `123450` -> `S$1,234.50`. */
export function formatMoney(cents: number | null | undefined): string {
  if (cents === null || cents === undefined || Number.isNaN(cents)) return '—'
  return sgd.format(cents / 100)
}

/** Format integer cents compactly for stat tiles, e.g. `123450000` -> `S$1.2M`. */
export function formatMoneyCompact(cents: number | null | undefined): string {
  if (cents === null || cents === undefined || Number.isNaN(cents)) return '—'
  return sgdCompact.format(cents / 100)
}

/** Format a whole number with thousands separators. */
export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return plainNumber.format(value)
}

/** Format an ISO date as `dd MMM yyyy`, e.g. `2026-03-04` -> `04 Mar 2026`. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleDateString('en-SG', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

/** Format an ISO timestamp as `dd MMM yyyy, HH:mm`. */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return `${formatDate(iso)}, ${date.toLocaleTimeString('en-SG', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })}`
}

/** Format a `YYYY-MM` payroll period as `Mar 2026`. */
export function formatPeriod(year: number, month: number): string {
  return new Date(year, month - 1, 1).toLocaleDateString('en-SG', {
    month: 'short',
    year: 'numeric',
  })
}

/** Render a decimal day count without a trailing `.0`, e.g. `2.5` days / `3` days. */
export function formatDays(days: number | string | null | undefined): string {
  if (days === null || days === undefined) return '—'
  const value = typeof days === 'string' ? Number.parseFloat(days) : days
  if (Number.isNaN(value)) return '—'
  return Number.isInteger(value) ? String(value) : value.toFixed(1)
}

/** Format hours to one decimal place, e.g. `7.5h`. */
export function formatHours(hours: number | string | null | undefined): string {
  if (hours === null || hours === undefined) return '—'
  const value = typeof hours === 'string' ? Number.parseFloat(hours) : hours
  if (Number.isNaN(value)) return '—'
  return `${value.toFixed(1)}h`
}

/** Turn `HR_MANAGER` into `HR Manager` for display. */
export function humaniseRole(role: string | null | undefined): string {
  if (!role) return '—'
  return role
    .split('_')
    .map((part) => (part === 'HR' ? 'HR' : part.charAt(0) + part.slice(1).toLowerCase()))
    .join(' ')
}

/** Turn an enum-style token such as `MANAGER_REVIEWED` into `Manager reviewed`. */
export function humanise(token: string | null | undefined): string {
  if (!token) return '—'
  const spaced = token.replace(/_/g, ' ').toLowerCase()
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

/** Build initials from a full name, e.g. `Tan Wei Ming` -> `TM`. */
export function initials(name: string | null | undefined): string {
  if (!name) return '?'
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

/**
 * Describe a days-to-expiry figure in words, e.g. `Expired 3 days ago`, `Due in 12 days`.
 * Returns an em dash when there is no expiry.
 */
export function describeExpiry(days: number | null | undefined): string {
  if (days === null || days === undefined) return '—'
  if (days < 0) return `Expired ${Math.abs(days)} day${Math.abs(days) === 1 ? '' : 's'} ago`
  if (days === 0) return 'Expires today'
  return `Due in ${days} day${days === 1 ? '' : 's'}`
}

/** Traffic-light band for an expiry countdown: red under 30 days, amber under 60. */
export function expiryTone(days: number | null | undefined): 'danger' | 'warning' | 'success' {
  if (days === null || days === undefined) return 'success'
  if (days < 30) return 'danger'
  if (days < 60) return 'warning'
  return 'success'
}

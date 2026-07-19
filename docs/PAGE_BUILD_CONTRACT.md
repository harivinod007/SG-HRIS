# Page Build Contract — FROZEN

Parent-owned (kr-orch-quick). **Read-only for page builders.** Every page in
`frontend/src/pages/` is built against exactly this surface. Do not add a component to
`src/components/`, do not edit `src/lib/`, `src/App.tsx`, `src/index.css`,
`tailwind.config.js`, or another batch's pages. If you need something the foundation does
not expose, compose it locally inside your own page file.

## 1. Data fetching — always via these hooks

```ts
import { useFetch, useAction, errorMessage } from '../lib/useApi'

const { data, loading, error, reload, setData } = useFetch<T>(path | null, deps?)
const [run, busy] = useAction()          // run(async () => …) with busy state
errorMessage(caught)                      // unknown -> readable string
```

`useFetch(null)` skips the request — use it for dependent queries (e.g. detail after an id
is chosen). A 401 is handled globally; never handle it per page.

## 2. HTTP client

```ts
import { api, ApiError, type Page } from '../lib/api'

api.get<T>(path, query?)      api.post<T>(path, body?)     api.patch<T>(path, body?)
api.put<T>(path, body?)       api.delete<T>(path)
api.download(path, fallbackName, query?)   // GIRO / IR8A / XLSX — triggers browser save
interface Page<T> { items: T[]; total: number; page: number; size: number }
```

`ApiError` carries `.status` and `.detail`. Surface `.detail` to the user on a failed
action — the backend's 409/422 messages are written to be read by a human.

## 3. State rendering — mandatory on every async surface

```tsx
import { DataState, TableSkeleton, StatSkeleton, LoadingBlock, EmptyState, ErrorState, Skeleton } from '../components/States'

<DataState
  loading={loading} error={error} isEmpty={!rows.length} onRetry={reload}
  emptyTitle="No payroll runs yet" emptyDescription="…" emptyAction={<button …/>}
  skeleton={<TableSkeleton rows={6} columns={5} />}
>
  …content…
</DataState>
```

A page that renders a bare `null`/blank while loading, or swallows an error, is **not
delivered**. Loading, empty and error are all required.

## 4. Components — exact signatures (do not invent props)

```tsx
// PageHeader.tsx
<PageHeader title description? breadcrumbs?={Crumb[]} actions?={ReactNode} />
<Section title? description? actions? >…</Section>          // card-wrapped block

// DataTable.tsx — NOTE: rowKey is REQUIRED, and DataTable renders its OWN
// loading / error / empty states. Do NOT wrap a DataTable in <DataState>.
interface Column<T> { key; header; render?: (row:T)=>ReactNode; sortable?; align?; className?; hideOnMobile?; sortValue? }
<DataTable
  rows={T[]} columns={Column<T>[]} rowKey={(row)=>string|number}   // rowKey REQUIRED
  loading? error? onRetry?                                          // built-in states
  emptyTitle? emptyDescription? emptyAction?
  onRowClick?={(row)=>void}
  searchable? searchPlaceholder? searchFields? toolbar?
  page? size? total? onPageChange?                                  // server pagination
/>
<Avatar name className? />

// Badge.tsx
type Tone = 'neutral'|'success'|'warning'|'danger'|'info'|'brand'
<Badge tone? >…</Badge>   <StatusBadge status={string} />   <Dot tone? />
toneForStatus(status) -> Tone      // maps API status strings to a tone; prefer it

// StatCard.tsx
<StatCard label value hint? tone? icon? />   <BarRow label value max tone? />
<Field label>{children}</Field>

// FormField.tsx
<FormField label error? hint? required? htmlFor? >…</FormField>
<TextInput … />  <TextArea … />  <Select options={{value,label}[]} … />
<MoneyInput valueCents onChangeCents … />    // integer cents in/out — never floats
<Checkbox label … />   <FileDropzone onFiles accept? … />

// Modal.tsx
<Modal open onClose title description? footer? size? >…</Modal>
<ConfirmDialog open onClose onConfirm title description? confirmLabel? tone? busy? />
<Drawer open onClose title? >…</Drawer>

// Tabs.tsx
<Tabs items={TabItem[]} value onChange />        // TabItem { id, label, badge? }
<SegmentedControl options value onChange />
<Stepper steps={{id,label}[]} currentId />

// Toast.tsx
const toast = useToast()      // toast.success(msg) | toast.error(msg) | toast.info(msg)
```

## 5. Formatting — never hand-roll

```ts
import { formatMoney, formatMoneyCompact, formatNumber, formatDate, formatDateTime,
         formatPeriod, formatDays, formatHours, humanise, humaniseRole, initials,
         describeExpiry, expiryTone } from '../lib/format'
```

**Money is integer cents everywhere.** `formatMoney(123450)` → `"S$1,234.50"`. Never
divide by 100 in a component. Never render a raw ISO date — use `formatDate`.

## 6. Roles

```ts
import { useAuth, HR_ROLES, SENSITIVE_ROLES, PAYROLL_ROLES, type Role } from '../lib/auth'
const { user } = useAuth()      // user.role, user.employee_id, user.full_name
```

Hiding a control by role is **UX only** — the backend guard is the security boundary.
Gate destructive/privileged actions in the UI *and* let the server's 403 surface as a toast.

## 7. Design language (already established — match it)

- Canvas `bg-canvas` (#FAFAF9), cards `.card`, hairline borders — **not** drop shadows.
- Crimson `brand-500` (#ED1B2E) is an **accent**: primary action, active nav, the mark.
  Never large crimson fills or crimson body text.
- Type scale: `text-display` `text-title` `text-heading` `text-body` `text-meta`
  `text-micro`. Neutrals are **stone**, never slate/gray.
- Buttons: `.btn-primary` `.btn-secondary` `.btn-ghost` `.btn-danger`. Inputs `.input`.
  Tables `.th` / `.td`. Numeric columns get `.tabular`.
- Responsive: usable from 375px up. Tables scroll horizontally in a wrapper; never let the
  page overflow.
- Accessibility: real `<button>`/`<label>`, `aria-*` on icon-only controls, visible focus
  rings, AA contrast.

**Reference implementation: `src/pages/Dashboard.tsx`.** Read it first. Match its density,
spacing rhythm, and state handling. That is the quality bar.

## 8. Non-negotiables

1. Every page renders **real seeded data** from the API. No mock arrays, no `Coming soon`,
   no `TODO`, no bare heading. A placeholder counts as **not delivered**.
2. TypeScript strict — `npx tsc --noEmit` must be clean. No `any`, no unused imports.
3. Every list has search/filter where the data warrants it; every table paginates.
4. Every mutation shows a toast on success **and** surfaces the server's `detail` on
   failure (409/422 carry meaningful messages — show them).
5. Do not add npm dependencies. Charts are styled divs (see `BarRow`).
6. Money via `formatMoney` from integer cents. Dates via `formatDate`.

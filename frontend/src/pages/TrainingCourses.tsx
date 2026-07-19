import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataTable } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { Badge } from '@/components/Badge'
import { DataState, StatSkeleton } from '@/components/States'
import { Modal, ConfirmDialog } from '@/components/Modal'
import { FormField, TextInput, TextArea, MoneyInput, Checkbox } from '@/components/FormField'
import { StatCard } from '@/components/StatCard'
import { useToast } from '@/components/Toast'
import { api, withQuery } from '@/lib/api'
import type { Page } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import { formatHours, formatMoney, formatNumber, humanise } from '@/lib/format'

interface TrainingSummary {
  total_courses: number
  mandatory_courses: number
  active_enrolments: number
  completions_last_30_days: number
  expiring_within_30_days: number
  mandatory_gaps: number
}

interface TrainingCourseRead {
  id: number
  code: string
  name: string
  provider: string | null
  category: string
  description: string | null
  duration_hours: number
  /** Integer CENTS — never divide by 100 here, formatMoney owns that. */
  cost: number
  is_mandatory: boolean
  renewal_months: number | null
  is_active: boolean
}

interface TrainingEnrolmentRead {
  id: number
  employee_id: number
  employee_name: string | null
  training_course_id: number
  course_name: string | null
  enrolled_on: string
  scheduled_on: string | null
  status: string
}

interface EmployeeRead {
  id: number
  staff_no: string
  full_name: string
  job_title: string | null
  department_name: string | null
  status: string
}

/** Enrolment roll-up for one course. `total === 0` is a real state, not an error. */
interface CourseStats {
  total: number
  completed: number
}

const PAGE_SIZE = 10
/** Enough rows to count every enrolment of a single course in one request. */
const ENROLMENT_SCAN_SIZE = 200
/** Catalogue scan used only to derive the category filter options. */
const CATEGORY_SCAN_PATH = '/api/training/courses?include_inactive=true&size=200'

const EMPTY_COURSE_FORM = {
  code: '',
  name: '',
  provider: '',
  category: '',
  description: '',
  duration_hours: '8',
  cost: 0,
  is_mandatory: false,
  renewal_months: '',
  is_active: true,
}

type CourseForm = typeof EMPTY_COURSE_FORM

/** Today as `YYYY-MM-DD`, the shape the API expects for date fields. */
function today(): string {
  return new Date().toISOString().slice(0, 10)
}

/**
 * Completion percentage for a course, guarding the zero-enrolment case.
 *
 * @param stats Enrolment roll-up, or undefined while the counts are still loading.
 * @returns A whole percentage 0-100; zero when nothing has been enrolled yet.
 */
function completionPercent(stats: CourseStats | undefined): number {
  if (!stats || stats.total <= 0) return 0
  return Math.round((stats.completed / stats.total) * 100)
}

/**
 * The training catalogue.
 *
 * Shows the training summary tiles, a filtered/paginated course catalogue with per-course
 * enrolment counts and completion rates, and the HR mutations: create a course, edit or
 * deactivate one, and bulk-enrol employees. Role gating here is UX only — the backend role
 * guard is the security boundary, so a server 403 still surfaces as an error toast.
 */
export default function TrainingCourses() {
  const toast = useToast()
  const { hasRole } = useAuth()
  const canManage = hasRole('ADMIN', 'HR_MANAGER', 'HR_EXEC')

  // ---------------------------------------------------------------- filters + catalogue
  const [page, setPage] = useState(1)
  const [category, setCategory] = useState('')
  const [mandatoryOnly, setMandatoryOnly] = useState(false)
  const [includeInactive, setIncludeInactive] = useState(false)

  const coursesPath = withQuery('/api/training/courses', {
    category: category || undefined,
    is_mandatory: mandatoryOnly ? true : undefined,
    include_inactive: includeInactive ? true : undefined,
    page,
    size: PAGE_SIZE,
  })

  const {
    data: coursePage,
    loading: coursesLoading,
    error: coursesError,
    reload: reloadCourses,
  } = useFetch<Page<TrainingCourseRead>>(coursesPath, [coursesPath])

  const {
    data: summary,
    loading: summaryLoading,
    error: summaryError,
    reload: reloadSummary,
    // Uptake tiles aggregate across the whole organisation and are HR-scoped on the server.
    // An employee browsing the catalogue must not request them, or every visit logs a 403.
  } = useFetch<TrainingSummary>(canManage ? '/api/training/summary' : null)

  // The category list must not shrink as the user filters, so it comes from an unfiltered
  // scan of the catalogue rather than from the current page of rows.
  const { data: categoryScan } = useFetch<Page<TrainingCourseRead>>(CATEGORY_SCAN_PATH)

  const courses = useMemo(() => coursePage?.items ?? [], [coursePage])

  const categoryOptions = useMemo(() => {
    const seen = new Set<string>()
    for (const course of categoryScan?.items ?? []) {
      if (course.category) seen.add(course.category)
    }
    return [...seen]
      .sort((left, right) => left.localeCompare(right, 'en-SG'))
      .map((value) => ({ value, label: humanise(value) }))
  }, [categoryScan])

  // ------------------------------------------------- per-course enrolment / completion
  const [stats, setStats] = useState<Record<number, CourseStats>>({})
  const [statsLoading, setStatsLoading] = useState(false)
  const [statsError, setStatsError] = useState<string | null>(null)

  const courseIdKey = courses.map((course) => course.id).join(',')

  const loadStats = useCallback(async () => {
    const ids = courseIdKey ? courseIdKey.split(',').map(Number) : []
    // Per-course enrolment counts read every employee's enrolments, so the endpoint is
    // HR-scoped. Employees see the catalogue without uptake figures rather than a 403 per row.
    if (ids.length === 0 || !canManage) {
      setStats({})
      setStatsError(null)
      return
    }
    setStatsLoading(true)
    setStatsError(null)
    try {
      const pages = await Promise.all(
        ids.map((id) =>
          api.get<Page<TrainingEnrolmentRead>>(
            withQuery('/api/training/enrolments', {
              training_course_id: id,
              page: 1,
              size: ENROLMENT_SCAN_SIZE,
            }),
          ),
        ),
      )
      const next: Record<number, CourseStats> = {}
      ids.forEach((id, index) => {
        const items = pages[index]?.items ?? []
        next[id] = {
          total: pages[index]?.total ?? items.length,
          completed: items.filter((item) => item.status === 'COMPLETED').length,
        }
      })
      setStats(next)
    } catch (caught) {
      setStatsError(errorMessage(caught))
    } finally {
      setStatsLoading(false)
    }
  }, [courseIdKey, canManage])

  useEffect(() => {
    void loadStats()
  }, [loadStats])

  /** Refresh everything that a mutation can invalidate. */
  function reloadAll() {
    reloadCourses()
    reloadSummary()
    void loadStats()
  }

  // ------------------------------------------------------------------ course create/edit
  const [courseModalOpen, setCourseModalOpen] = useState(false)
  const [editing, setEditing] = useState<TrainingCourseRead | null>(null)
  const [courseForm, setCourseForm] = useState<CourseForm>(EMPTY_COURSE_FORM)
  const [courseFormError, setCourseFormError] = useState<string | null>(null)
  const [runCourse, courseBusy] = useAction()

  function openCreate() {
    setEditing(null)
    setCourseForm(EMPTY_COURSE_FORM)
    setCourseFormError(null)
    setCourseModalOpen(true)
  }

  function openEdit(course: TrainingCourseRead) {
    setEditing(course)
    setCourseForm({
      code: course.code,
      name: course.name,
      provider: course.provider ?? '',
      category: course.category,
      description: course.description ?? '',
      duration_hours: String(course.duration_hours),
      cost: course.cost,
      is_mandatory: course.is_mandatory,
      renewal_months: course.renewal_months === null ? '' : String(course.renewal_months),
      is_active: course.is_active,
    })
    setCourseFormError(null)
    setCourseModalOpen(true)
  }

  async function submitCourse(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setCourseFormError(null)

    const duration = Number(courseForm.duration_hours)
    if (!Number.isFinite(duration) || duration <= 0) {
      setCourseFormError('Duration must be a positive number of hours.')
      return
    }
    const renewal = courseForm.renewal_months === '' ? null : Number(courseForm.renewal_months)
    if (renewal !== null && (!Number.isInteger(renewal) || renewal <= 0)) {
      setCourseFormError('Renewal period must be a whole number of months, or left blank.')
      return
    }

    const shared = {
      name: courseForm.name.trim(),
      provider: courseForm.provider.trim() || null,
      category: courseForm.category.trim(),
      description: courseForm.description.trim() || null,
      duration_hours: duration,
      cost: courseForm.cost,
      is_mandatory: courseForm.is_mandatory,
      renewal_months: renewal,
    }

    try {
      if (editing) {
        await runCourse(() =>
          api.patch(`/api/training/courses/${editing.id}`, {
            ...shared,
            is_active: courseForm.is_active,
          }),
        )
        toast.success(`Course ${editing.code} updated.`)
      } else {
        await runCourse(() =>
          api.post('/api/training/courses', { ...shared, code: courseForm.code.trim() }),
        )
        toast.success('Course added to the catalogue.')
      }
      setCourseModalOpen(false)
      reloadAll()
    } catch (caught) {
      const message = errorMessage(caught)
      setCourseFormError(message)
      toast.error(message)
    }
  }

  // ---------------------------------------------------------------------- deactivation
  const [deactivating, setDeactivating] = useState<TrainingCourseRead | null>(null)
  const [runDeactivate, deactivateBusy] = useAction()

  async function confirmDeactivate() {
    if (!deactivating) return
    try {
      await runDeactivate(() =>
        api.patch(`/api/training/courses/${deactivating.id}`, { is_active: false }),
      )
      toast.success(`${deactivating.code} deactivated. Existing records are retained.`)
      setDeactivating(null)
      reloadAll()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  // ------------------------------------------------------------------------- enrolment
  const [enrolCourse, setEnrolCourse] = useState<TrainingCourseRead | null>(null)
  const [employeeSearch, setEmployeeSearch] = useState('')
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [enrolledOn, setEnrolledOn] = useState(today)
  const [scheduledOn, setScheduledOn] = useState('')
  const [enrolError, setEnrolError] = useState<string | null>(null)
  const [runEnrol, enrolBusy] = useAction()

  const employeePath = enrolCourse
    ? withQuery('/api/employees', {
        search: employeeSearch.trim() || undefined,
        status: 'ACTIVE',
        page: 1,
        size: 50,
      })
    : null

  const {
    data: employeePage,
    loading: employeesLoading,
    error: employeesError,
    reload: reloadEmployees,
  } = useFetch<Page<EmployeeRead>>(employeePath, [employeePath])

  const employees = employeePage?.items ?? []

  function openEnrol(course: TrainingCourseRead) {
    setEnrolCourse(course)
    setEmployeeSearch('')
    setSelectedIds([])
    setEnrolledOn(today())
    setScheduledOn('')
    setEnrolError(null)
  }

  function toggleEmployee(id: number, checked: boolean) {
    setSelectedIds((current) =>
      checked ? [...new Set([...current, id])] : current.filter((value) => value !== id),
    )
  }

  /**
   * POST one enrolment per selected employee and report the outcome honestly.
   *
   * Each row is settled independently, so a duplicate-enrolment 409 on one employee never
   * hides the rows that did succeed — and never lets the page claim a clean success.
   */
  async function submitEnrol(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!enrolCourse) return
    setEnrolError(null)
    if (selectedIds.length === 0) {
      setEnrolError('Select at least one employee to enrol.')
      return
    }

    const courseId = enrolCourse.id
    const results = await runEnrol(() =>
      Promise.allSettled(
        selectedIds.map((employeeId) =>
          api.post('/api/training/enrolments', {
            employee_id: employeeId,
            training_course_id: courseId,
            enrolled_on: enrolledOn,
            scheduled_on: scheduledOn || null,
          }),
        ),
      ),
    )

    const failures = results.flatMap((result) =>
      result.status === 'rejected' ? [errorMessage(result.reason)] : [],
    )
    const succeeded = results.length - failures.length

    if (failures.length === 0) {
      toast.success(`${succeeded} enrolled on ${enrolCourse.name}.`)
      setEnrolCourse(null)
      reloadAll()
      return
    }

    // Partial (or total) failure: keep the dialog open so the user can see and retry.
    const unique = [...new Set(failures)].join(' · ')
    const message =
      succeeded > 0
        ? `${succeeded} enrolled, ${failures.length} failed: ${unique}`
        : `All ${failures.length} enrolments failed: ${unique}`
    setEnrolError(message)
    toast.error(message)
    setSelectedIds([])
    reloadAll()
  }

  // ---------------------------------------------------------------------------- columns
  const columns: Column<TrainingCourseRead>[] = [
    {
      key: 'course',
      header: 'Course',
      render: (row) => (
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <p className="font-semibold text-stone-800">{row.name}</p>
            {row.is_mandatory && <Badge tone="brand">Mandatory</Badge>}
            {!row.is_active && <Badge tone="neutral">Inactive</Badge>}
          </div>
          <p className="text-micro text-stone-500">
            {row.code} · {humanise(row.category)}
            {row.provider ? ` · ${row.provider}` : ''}
          </p>
        </div>
      ),
      sortValue: (row) => row.name,
    },
    {
      key: 'duration',
      header: 'Duration',
      align: 'right',
      render: (row) => <span className="tabular">{formatHours(row.duration_hours)}</span>,
      sortValue: (row) => row.duration_hours,
      hideOnMobile: true,
    },
    {
      key: 'cost',
      header: 'Cost',
      align: 'right',
      render: (row) => <span className="tabular">{formatMoney(row.cost)}</span>,
      sortValue: (row) => row.cost,
      hideOnMobile: true,
    },
    {
      key: 'renewal',
      header: 'Renewal',
      render: (row) =>
        row.renewal_months === null ? (
          <span className="text-stone-400">No expiry</span>
        ) : (
          <span className="tabular">Every {row.renewal_months} mo</span>
        ),
      sortValue: (row) => row.renewal_months ?? Number.MAX_SAFE_INTEGER,
      hideOnMobile: true,
    },
    {
      key: 'uptake',
      header: 'Enrolment & completion',
      render: (row) => {
        const courseStats = stats[row.id]
        if (statsError) {
          return <span className="text-micro text-red-600">Counts unavailable</span>
        }
        if (!courseStats) {
          return (
            <span className="text-micro text-stone-400">
              {statsLoading ? 'Counting…' : '—'}
            </span>
          )
        }
        if (courseStats.total === 0) {
          return <span className="text-micro text-stone-400">No enrolments yet</span>
        }
        const percent = completionPercent(courseStats)
        return (
          <div className="min-w-[8rem]">
            <div className="flex items-center justify-between gap-2 text-micro text-stone-500">
              <span className="tabular">
                {formatNumber(courseStats.total)} enrolled
              </span>
              <span className="tabular font-semibold text-stone-700">{percent}%</span>
            </div>
            <div
              className="mt-1 h-1.5 overflow-hidden rounded-full bg-stone-100"
              role="img"
              aria-label={`${row.name}: ${courseStats.completed} of ${courseStats.total} completed (${percent}%)`}
            >
              <div
                className={`h-full rounded-full ${percent >= 80 ? 'bg-emerald-500' : percent >= 40 ? 'bg-amber-500' : 'bg-brand-500'}`}
                style={{ width: `${Math.max(percent, 2)}%` }}
              />
            </div>
          </div>
        )
      },
      sortValue: (row) => completionPercent(stats[row.id]),
    },
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (row) => (
        <div className="flex justify-end gap-1.5">
          <button
            type="button"
            className="btn-secondary px-2.5 py-1 text-micro"
            onClick={() => openEnrol(row)}
            disabled={!row.is_active}
            title={row.is_active ? undefined : 'Inactive courses cannot take new enrolments'}
          >
            Enrol
          </button>
          {canManage && (
            <>
              <button
                type="button"
                className="btn-ghost px-2.5 py-1 text-micro"
                onClick={() => openEdit(row)}
              >
                Edit
              </button>
              {row.is_active && (
                <button
                  type="button"
                  className="btn-ghost px-2.5 py-1 text-micro text-red-600"
                  onClick={() => setDeactivating(row)}
                >
                  Deactivate
                </button>
              )}
            </>
          )}
        </div>
      ),
    },
  ]

  return (
    <>
      <PageHeader
        title="Training courses"
        description="The training catalogue — mandatory and elective courses, their uptake, and bulk enrolment."
        actions={
          canManage && (
            <button type="button" className="btn-primary" onClick={openCreate}>
              New course
            </button>
          )
        }
      />

      <Section title="Overview">
        <DataState
          loading={summaryLoading}
          error={summaryError}
          onRetry={reloadSummary}
          isEmpty={!summary}
          emptyTitle="No training summary"
          emptyDescription="The summary becomes available once the catalogue has courses."
          skeleton={<StatSkeleton count={6} />}
        >
          {summary && (
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
              <StatCard label="Courses" value={formatNumber(summary.total_courses)} />
              <StatCard
                label="Mandatory"
                value={formatNumber(summary.mandatory_courses)}
                tone="brand"
              />
              <StatCard
                label="Active enrolments"
                value={formatNumber(summary.active_enrolments)}
                tone="info"
              />
              <StatCard
                label="Completed 30d"
                value={formatNumber(summary.completions_last_30_days)}
                tone="success"
              />
              <StatCard
                label="Expiring 30d"
                value={formatNumber(summary.expiring_within_30_days)}
                tone="warning"
                hint="Certifications due for renewal"
              />
              <StatCard
                label="Mandatory gaps"
                value={formatNumber(summary.mandatory_gaps)}
                tone={summary.mandatory_gaps > 0 ? 'danger' : 'success'}
                hint="Employees missing a required course"
              />
            </div>
          )}
        </DataState>
      </Section>

      <Section
        title="Catalogue"
        description="Enrolment counts and completion rates are read live from the enrolment ledger."
      >
        <DataTable
          rows={courses}
          columns={columns}
          rowKey={(row) => row.id}
          loading={coursesLoading}
          error={coursesError}
          onRetry={reloadCourses}
          searchable
          searchPlaceholder="Search courses on this page…"
          searchFields={(row) => `${row.code} ${row.name} ${row.category} ${row.provider ?? ''}`}
          emptyTitle="No courses match these filters"
          emptyDescription="Clear a filter, or add a course to the catalogue."
          page={page}
          size={PAGE_SIZE}
          total={coursePage?.total}
          onPageChange={setPage}
          toolbar={
            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-1.5 text-meta text-stone-600">
                <span className="whitespace-nowrap">Category</span>
                <select
                  className="input w-auto py-1.5 text-meta"
                  aria-label="Filter by category"
                  value={category}
                  onChange={(event) => {
                    setCategory(event.target.value)
                    setPage(1)
                  }}
                >
                  <option value="">All categories</option>
                  {categoryOptions.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <Checkbox
                label="Mandatory only"
                checked={mandatoryOnly}
                onChange={(checked) => {
                  setMandatoryOnly(checked)
                  setPage(1)
                }}
              />
              <Checkbox
                label="Include inactive"
                checked={includeInactive}
                onChange={(checked) => {
                  setIncludeInactive(checked)
                  setPage(1)
                }}
              />
            </div>
          }
        />
        {statsError && (
          <p role="alert" className="mt-2 flex flex-wrap items-center gap-2 text-meta text-red-600">
            Enrolment counts could not be loaded: {statsError}
            <button type="button" className="btn-secondary px-2.5 py-1 text-micro" onClick={() => void loadStats()}>
              Retry counts
            </button>
          </p>
        )}
      </Section>

      {/* ------------------------------------------------------------- course form modal */}
      <Modal
        open={courseModalOpen}
        onClose={() => setCourseModalOpen(false)}
        title={editing ? `Edit ${editing.code}` : 'New course'}
        description={
          editing
            ? 'The course code is immutable — existing enrolments reference it.'
            : 'Adds a course to the catalogue. Mandatory courses appear in compliance gap counts.'
        }
        size="lg"
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setCourseModalOpen(false)}
              disabled={courseBusy}
            >
              Cancel
            </button>
            <button type="submit" form="course-form" className="btn-primary" disabled={courseBusy}>
              {courseBusy ? 'Saving…' : editing ? 'Save changes' : 'Create course'}
            </button>
          </>
        }
      >
        <form id="course-form" className="space-y-4" onSubmit={submitCourse}>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <TextInput
              label="Code"
              required
              disabled={editing !== null}
              value={courseForm.code}
              hint={editing ? 'Immutable once created' : 'e.g. WSQ-FS-01'}
              onChange={(event) =>
                setCourseForm((current) => ({ ...current, code: event.target.value }))
              }
            />
            <TextInput
              label="Category"
              required
              list="training-category-options"
              value={courseForm.category}
              hint="Reuse an existing category where possible"
              onChange={(event) =>
                setCourseForm((current) => ({ ...current, category: event.target.value }))
              }
            />
            <datalist id="training-category-options">
              {categoryOptions.map((option) => (
                <option key={option.value} value={option.value} />
              ))}
            </datalist>
          </div>
          <TextInput
            label="Name"
            required
            value={courseForm.name}
            onChange={(event) =>
              setCourseForm((current) => ({ ...current, name: event.target.value }))
            }
          />
          <TextInput
            label="Provider"
            value={courseForm.provider}
            hint="Optional — the external training provider"
            onChange={(event) =>
              setCourseForm((current) => ({ ...current, provider: event.target.value }))
            }
          />
          <TextArea
            label="Description"
            value={courseForm.description}
            onChange={(event) =>
              setCourseForm((current) => ({ ...current, description: event.target.value }))
            }
          />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <TextInput
              label="Duration (hours)"
              type="number"
              min={0.5}
              step={0.5}
              required
              value={courseForm.duration_hours}
              onChange={(event) =>
                setCourseForm((current) => ({ ...current, duration_hours: event.target.value }))
              }
            />
            <MoneyInput
              label="Cost per seat"
              valueCents={courseForm.cost}
              onChangeCents={(cents) => setCourseForm((current) => ({ ...current, cost: cents }))}
            />
            <TextInput
              label="Renewal (months)"
              type="number"
              min={1}
              step={1}
              value={courseForm.renewal_months}
              hint="Blank = never expires"
              onChange={(event) =>
                setCourseForm((current) => ({ ...current, renewal_months: event.target.value }))
              }
            />
          </div>
          <div className="space-y-2.5 border-t border-stone-100 pt-3">
            <Checkbox
              label="Mandatory"
              description="Counted against every employee for compliance gaps."
              checked={courseForm.is_mandatory}
              onChange={(checked) =>
                setCourseForm((current) => ({ ...current, is_mandatory: checked }))
              }
            />
            {editing && (
              <Checkbox
                label="Active"
                description="Inactive courses stay in reports but cannot take new enrolments."
                checked={courseForm.is_active}
                onChange={(checked) =>
                  setCourseForm((current) => ({ ...current, is_active: checked }))
                }
              />
            )}
          </div>
          {courseFormError && (
            <p role="alert" className="text-meta text-red-600">
              {courseFormError}
            </p>
          )}
        </form>
      </Modal>

      {/* ----------------------------------------------------------------- enrol modal */}
      <Modal
        open={enrolCourse !== null}
        onClose={() => setEnrolCourse(null)}
        title={enrolCourse ? `Enrol employees — ${enrolCourse.name}` : 'Enrol employees'}
        description="One enrolment is created per selected employee. Each row is reported independently."
        size="lg"
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setEnrolCourse(null)}
              disabled={enrolBusy}
            >
              Cancel
            </button>
            <button type="submit" form="enrol-form" className="btn-primary" disabled={enrolBusy}>
              {enrolBusy
                ? 'Enrolling…'
                : `Enrol ${selectedIds.length || ''} ${selectedIds.length === 1 ? 'employee' : 'employees'}`.trim()}
            </button>
          </>
        }
      >
        <form id="enrol-form" className="space-y-4" onSubmit={submitEnrol}>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <FormField label="Enrolled on" required>
              <input
                type="date"
                required
                className="input"
                value={enrolledOn}
                onChange={(event) => setEnrolledOn(event.target.value)}
              />
            </FormField>
            <FormField label="Scheduled on" hint="Optional — the session date">
              <input
                type="date"
                className="input"
                value={scheduledOn}
                onChange={(event) => setScheduledOn(event.target.value)}
              />
            </FormField>
          </div>

          <div>
            <label htmlFor="enrol-employee-search" className="mb-1 block text-meta font-semibold text-stone-700">
              Employees
            </label>
            <input
              id="enrol-employee-search"
              type="search"
              className="input"
              placeholder="Search active employees by name or staff number…"
              value={employeeSearch}
              onChange={(event) => setEmployeeSearch(event.target.value)}
            />
            <div className="mt-2 max-h-64 overflow-y-auto rounded-card border border-stone-200">
              <DataState
                loading={employeesLoading}
                error={employeesError}
                onRetry={reloadEmployees}
                isEmpty={employees.length === 0}
                emptyTitle="No active employees match"
                emptyDescription="Adjust the search to find someone to enrol."
              >
                <ul className="divide-y divide-stone-100">
                  {employees.map((employee) => (
                    <li key={employee.id} className="px-3 py-2">
                      <Checkbox
                        label={`${employee.full_name} · ${employee.staff_no}`}
                        description={
                          [employee.job_title, employee.department_name]
                            .filter(Boolean)
                            .join(' · ') || undefined
                        }
                        checked={selectedIds.includes(employee.id)}
                        onChange={(checked) => toggleEmployee(employee.id, checked)}
                      />
                    </li>
                  ))}
                </ul>
              </DataState>
            </div>
            <p className="mt-1.5 text-micro text-stone-500">
              {selectedIds.length === 0
                ? 'Nobody selected yet.'
                : `${selectedIds.length} selected. Selections survive a search change.`}
            </p>
          </div>

          {enrolError && (
            <p role="alert" className="text-meta text-red-600">
              {enrolError}
            </p>
          )}
        </form>
      </Modal>

      <ConfirmDialog
        open={deactivating !== null}
        onClose={() => setDeactivating(null)}
        onConfirm={confirmDeactivate}
        title="Deactivate course"
        message={
          deactivating
            ? `${deactivating.name} (${deactivating.code}) will stop accepting new enrolments. Existing enrolments and training records are kept.`
            : ''
        }
        confirmLabel="Deactivate"
        tone="danger"
        busy={deactivateBusy}
      />
    </>
  )
}

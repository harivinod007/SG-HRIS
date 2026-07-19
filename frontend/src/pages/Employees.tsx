import { useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { PageHeader } from '@/components/PageHeader'
import { DataTable, Avatar } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { StatusBadge } from '@/components/Badge'
import { Modal } from '@/components/Modal'
import { TextInput, Select, MoneyInput } from '@/components/FormField'
import { useToast } from '@/components/Toast'
import { useFetch, useAction, errorMessage } from '@/lib/useApi'
import { api } from '@/lib/api'
import type { Page } from '@/lib/api'
import { formatDate } from '@/lib/format'

interface EmployeeRow {
  id: number
  staff_no: string
  full_name: string
  email: string
  department_name: string | null
  job_title: string
  employment_type: string
  status: string
  join_date: string
}

interface DepartmentOption {
  id: number
  name: string
}

const EMPLOYMENT_TYPES = [
  { value: 'FULL_TIME', label: 'Full time' },
  { value: 'PART_TIME', label: 'Part time' },
  { value: 'CONTRACT', label: 'Contract' },
  { value: 'INTERN', label: 'Intern' },
]

const EMPLOYEE_STATUSES = [
  { value: 'PROBATION', label: 'Probation' },
  { value: 'ACTIVE', label: 'Active' },
  { value: 'NOTICE', label: 'Notice' },
  { value: 'INACTIVE', label: 'Inactive' },
]

const WORK_PASS_TYPES = [
  { value: 'CITIZEN', label: 'Citizen' },
  { value: 'PR', label: 'PR' },
  { value: 'EP', label: 'EP' },
  { value: 'SP', label: 'SP' },
  { value: 'WP', label: 'WP' },
]

const SIZE = 20

interface NewEmployeeForm {
  staff_no: string
  first_name: string
  last_name: string
  email: string
  phone: string
  department_id: string
  job_title: string
  employment_type: string
  status: string
  join_date: string
  work_pass_type: string
  basic_salary_cents: number
}

const EMPTY_FORM: NewEmployeeForm = {
  staff_no: '',
  first_name: '',
  last_name: '',
  email: '',
  phone: '',
  department_id: '',
  job_title: 'Staff',
  employment_type: 'FULL_TIME',
  status: 'PROBATION',
  join_date: '',
  work_pass_type: 'CITIZEN',
  basic_salary_cents: 0,
}

export default function Employees() {
  const navigate = useNavigate()
  const toast = useToast()

  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [departmentId, setDepartmentId] = useState('')
  const [status, setStatus] = useState('')
  const [employmentType, setEmploymentType] = useState('')

  const [modalOpen, setModalOpen] = useState(false)
  const [form, setForm] = useState<NewEmployeeForm>(EMPTY_FORM)
  const [formError, setFormError] = useState<string | null>(null)
  const [run, busy] = useAction()

  const query = new URLSearchParams()
  query.set('page', String(page))
  query.set('size', String(SIZE))
  if (search.trim()) query.set('search', search.trim())
  if (departmentId) query.set('department_id', departmentId)
  if (status) query.set('status', status)
  if (employmentType) query.set('employment_type', employmentType)

  const {
    data: employeePage,
    loading,
    error,
    reload,
  } = useFetch<Page<EmployeeRow>>(`/api/employees?${query.toString()}`, [
    page,
    search,
    departmentId,
    status,
    employmentType,
  ])

  const { data: departments } = useFetch<DepartmentOption[]>('/api/departments')

  function updateFilter(setter: (value: string) => void) {
    return (value: string) => {
      setPage(1)
      setter(value)
    }
  }

  function openModal() {
    setForm(EMPTY_FORM)
    setFormError(null)
    setModalOpen(true)
  }

  async function submitNewEmployee() {
    setFormError(null)
    if (!form.staff_no || !form.first_name || !form.last_name || !form.email || !form.join_date) {
      setFormError('Staff number, name, email and join date are required.')
      return
    }
    try {
      await run(() =>
        api.post('/api/employees', {
          staff_no: form.staff_no,
          first_name: form.first_name,
          last_name: form.last_name,
          email: form.email,
          phone: form.phone || null,
          department_id: form.department_id ? Number(form.department_id) : null,
          job_title: form.job_title || 'Staff',
          employment_type: form.employment_type,
          status: form.status,
          join_date: form.join_date,
          work_pass_type: form.work_pass_type,
          basic_salary: form.basic_salary_cents,
        }),
      )
      setModalOpen(false)
      toast.success(
        'Employee created. An onboarding case has been opened and IT and the hiring manager have been notified.',
      )
      reload()
    } catch (caught) {
      setFormError(errorMessage(caught))
      toast.error(errorMessage(caught))
    }
  }

  const columns: Column<EmployeeRow>[] = [
    {
      key: 'name',
      header: 'Employee',
      sortValue: (row) => row.full_name,
      render: (row) => (
        <div className="flex items-center gap-2.5">
          <Avatar name={row.full_name} />
          <div className="min-w-0">
            <p className="truncate text-body font-medium text-stone-800">{row.full_name}</p>
            <p className="text-micro text-stone-500">{row.staff_no}</p>
          </div>
        </div>
      ),
    },
    {
      key: 'department',
      header: 'Department',
      sortValue: (row) => row.department_name ?? '',
      render: (row) => row.department_name ?? <span className="text-stone-400">—</span>,
      hideOnMobile: true,
    },
    {
      key: 'job_title',
      header: 'Job title',
      sortValue: (row) => row.job_title,
      render: (row) => row.job_title,
      hideOnMobile: true,
    },
    {
      key: 'employment_type',
      header: 'Type',
      render: (row) =>
        EMPLOYMENT_TYPES.find((option) => option.value === row.employment_type)?.label ??
        row.employment_type,
      hideOnMobile: true,
    },
    {
      key: 'status',
      header: 'Status',
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: 'join_date',
      header: 'Joined',
      sortValue: (row) => row.join_date,
      render: (row) => <span className="tabular">{formatDate(row.join_date)}</span>,
      align: 'right',
      hideOnMobile: true,
    },
  ]

  return (
    <>
      <PageHeader
        title="Employees"
        description="The Society's full employee roster."
        actions={
          <button type="button" className="btn-primary" onClick={openModal}>
            New employee
          </button>
        }
      />

      <DataTable
        rows={employeePage?.items ?? []}
        columns={columns}
        rowKey={(row) => row.id}
        loading={loading}
        error={error}
        onRetry={reload}
        onRowClick={(row) => navigate(`/employees/${row.id}`)}
        emptyTitle="No employees found"
        emptyDescription="Try adjusting your search or filters."
        page={employeePage?.page ?? page}
        size={employeePage?.size ?? SIZE}
        total={employeePage?.total ?? 0}
        onPageChange={setPage}
        toolbar={
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[12rem] flex-1">
              <input
                type="search"
                value={search}
                onChange={(event) => updateFilter(setSearch)(event.target.value)}
                placeholder="Search name or staff no…"
                aria-label="Search employees"
                className="input py-1.5 text-meta"
              />
            </div>
            <select
              value={departmentId}
              onChange={(event) => updateFilter(setDepartmentId)(event.target.value)}
              aria-label="Filter by department"
              className="input w-auto py-1.5 text-meta"
            >
              <option value="">All departments</option>
              {(departments ?? []).map((department) => (
                <option key={department.id} value={department.id}>
                  {department.name}
                </option>
              ))}
            </select>
            <select
              value={status}
              onChange={(event) => updateFilter(setStatus)(event.target.value)}
              aria-label="Filter by status"
              className="input w-auto py-1.5 text-meta"
            >
              <option value="">All statuses</option>
              {EMPLOYEE_STATUSES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <select
              value={employmentType}
              onChange={(event) => updateFilter(setEmploymentType)(event.target.value)}
              aria-label="Filter by employment type"
              className="input w-auto py-1.5 text-meta"
            >
              <option value="">All types</option>
              {EMPLOYMENT_TYPES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
        }
      />

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="New employee"
        description="Creates the employee record and opens their onboarding case."
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button type="button" className="btn-primary" onClick={submitNewEmployee} disabled={busy}>
              {busy ? 'Creating…' : 'Create employee'}
            </button>
          </>
        }
      >
        <div className="space-y-4">
          {formError && (
            <p role="alert" className="text-meta text-red-600">
              {formError}
            </p>
          )}
          <div className="grid grid-cols-2 gap-3">
            <TextInput
              label="Staff number"
              required
              value={form.staff_no}
              onChange={(event) => setForm((f) => ({ ...f, staff_no: event.target.value }))}
            />
            <TextInput
              label="Email"
              type="email"
              required
              value={form.email}
              onChange={(event) => setForm((f) => ({ ...f, email: event.target.value }))}
            />
            <TextInput
              label="First name"
              required
              value={form.first_name}
              onChange={(event) => setForm((f) => ({ ...f, first_name: event.target.value }))}
            />
            <TextInput
              label="Last name"
              required
              value={form.last_name}
              onChange={(event) => setForm((f) => ({ ...f, last_name: event.target.value }))}
            />
            <TextInput
              label="Phone"
              value={form.phone}
              onChange={(event) => setForm((f) => ({ ...f, phone: event.target.value }))}
            />
            <TextInput
              label="Join date"
              type="date"
              required
              value={form.join_date}
              onChange={(event) => setForm((f) => ({ ...f, join_date: event.target.value }))}
            />
            <Select
              label="Department"
              value={form.department_id}
              onChange={(event) => setForm((f) => ({ ...f, department_id: event.target.value }))}
              placeholder="Unassigned"
              options={(departments ?? []).map((department) => ({
                value: department.id,
                label: department.name,
              }))}
            />
            <TextInput
              label="Job title"
              value={form.job_title}
              onChange={(event) => setForm((f) => ({ ...f, job_title: event.target.value }))}
            />
            <Select
              label="Employment type"
              value={form.employment_type}
              onChange={(event) => setForm((f) => ({ ...f, employment_type: event.target.value }))}
              options={EMPLOYMENT_TYPES}
            />
            <Select
              label="Status"
              value={form.status}
              onChange={(event) => setForm((f) => ({ ...f, status: event.target.value }))}
              options={EMPLOYEE_STATUSES}
            />
            <Select
              label="Work pass"
              value={form.work_pass_type}
              onChange={(event) => setForm((f) => ({ ...f, work_pass_type: event.target.value }))}
              options={WORK_PASS_TYPES}
            />
            <MoneyInput
              label="Basic salary"
              valueCents={form.basic_salary_cents}
              onChangeCents={(cents) => setForm((f) => ({ ...f, basic_salary_cents: cents }))}
            />
          </div>
        </div>
      </Modal>
    </>
  )
}

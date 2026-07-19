import { useMemo, useState } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { DataTable, Avatar } from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { Badge, StatusBadge } from '@/components/Badge'
import { Modal, ConfirmDialog } from '@/components/Modal'
import { TextInput, Select } from '@/components/FormField'
import { DataState, TableSkeleton } from '@/components/States'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import type { Page } from '@/lib/api'
import { useFetch, useAction, errorMessage } from '@/lib/useApi'
import { formatDate, formatDateTime, humaniseRole } from '@/lib/format'

interface UserRow {
  id: number
  email: string
  role: string
  employee_id: number | null
  employee_name: string | null
  employee_staff_no: string | null
  is_active: boolean
  created_at: string
  last_login_at: string | null
}

interface RoleMatrixEntry {
  role: string
  description: string
  permissions: string[]
}

interface RoleMatrixResponse {
  roles: RoleMatrixEntry[]
}

interface NewUserForm {
  email: string
  password: string
  role: string
  employee_id: string
}

const ROLES: { value: string; label: string }[] = [
  { value: 'ADMIN', label: 'Admin' },
  { value: 'HR_MANAGER', label: 'HR Manager' },
  { value: 'HR_EXEC', label: 'HR Executive' },
  { value: 'PAYROLL_OFFICER', label: 'Payroll Officer' },
  { value: 'MANAGER', label: 'Manager' },
  { value: 'EMPLOYEE', label: 'Employee' },
]

const SIZE = 25

const EMPTY_FORM: NewUserForm = {
  email: '',
  password: '',
  role: 'EMPLOYEE',
  employee_id: '',
}

export default function AdminUsersRoles() {
  const toast = useToast()
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [activeFilter, setActiveFilter] = useState('')

  const [createOpen, setCreateOpen] = useState(false)
  const [form, setForm] = useState<NewUserForm>(EMPTY_FORM)
  const [formError, setFormError] = useState<string | null>(null)
  const [runAction, busy] = useAction()

  const [resetUser, setResetUser] = useState<UserRow | null>(null)
  const [newPassword, setNewPassword] = useState('')
  const [resetError, setResetError] = useState<string | null>(null)

  const [roleUser, setRoleUser] = useState<UserRow | null>(null)
  const [roleValue, setRoleValue] = useState('')

  const [confirmDeactivate, setConfirmDeactivate] = useState<UserRow | null>(null)

  const query = new URLSearchParams()
  query.set('page', String(page))
  query.set('size', String(SIZE))
  if (search.trim()) query.set('search', search.trim())
  if (roleFilter) query.set('role', roleFilter)
  if (activeFilter) query.set('is_active', activeFilter)

  const {
    data: userPage,
    loading,
    error,
    reload,
  } = useFetch<Page<UserRow>>(`/api/admin/users?${query.toString()}`, [
    page,
    search,
    roleFilter,
    activeFilter,
  ])

  const { data: roleMatrix, loading: matrixLoading } = useFetch<RoleMatrixResponse>(
    '/api/admin/role-matrix',
  )

  function updateFilter(setter: (value: string) => void) {
    return (value: string) => {
      setPage(1)
      setter(value)
    }
  }

  function openCreate() {
    setForm(EMPTY_FORM)
    setFormError(null)
    setCreateOpen(true)
  }

  async function submitCreate() {
    setFormError(null)
    if (!form.email || !form.password || !form.role) {
      setFormError('Email, password and role are required.')
      return
    }
    if (form.password.length < 8) {
      setFormError('Password must be at least 8 characters.')
      return
    }
    try {
      await runAction(() =>
        api.post('/api/admin/users', {
          email: form.email,
          password: form.password,
          role: form.role,
          employee_id: form.employee_id ? Number(form.employee_id) : null,
        }),
      )
      setCreateOpen(false)
      toast.success('User account created.')
      reload()
    } catch (caught) {
      const message = errorMessage(caught)
      setFormError(message)
      toast.error(message)
    }
  }

  async function toggleActive(user: UserRow) {
    if (user.is_active) {
      setConfirmDeactivate(user)
      return
    }
    try {
      await runAction(() => api.post(`/api/admin/users/${user.id}/activate`, {}))
      toast.success('User activated.')
      reload()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  async function confirmDeactivation() {
    if (!confirmDeactivate) return
    try {
      await runAction(() =>
        api.post(`/api/admin/users/${confirmDeactivate.id}/deactivate`, {}),
      )
      toast.success('User deactivated.')
      setConfirmDeactivate(null)
      reload()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  async function submitReset() {
    setResetError(null)
    if (!resetUser) return
    if (newPassword.length < 8) {
      setResetError('Password must be at least 8 characters.')
      return
    }
    try {
      await runAction(() =>
        api.post(`/api/admin/users/${resetUser.id}/reset-password`, {
          new_password: newPassword,
        }),
      )
      toast.success('Password reset.')
      setResetUser(null)
      setNewPassword('')
    } catch (caught) {
      const message = errorMessage(caught)
      setResetError(message)
      toast.error(message)
    }
  }

  async function submitRoleChange() {
    if (!roleUser || !roleValue) return
    try {
      await runAction(() =>
        api.patch(`/api/admin/users/${roleUser.id}`, { role: roleValue }),
      )
      toast.success(`Role updated to ${humaniseRole(roleValue)}.`)
      setRoleUser(null)
      reload()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  const columns: Column<UserRow>[] = useMemo(
    () => [
      {
        key: 'user',
        header: 'User',
        sortValue: (row) => row.email,
        render: (row) => (
          <div className="flex items-center gap-2.5">
            <Avatar name={row.employee_name ?? row.email} />
            <div className="min-w-0">
              <p className="truncate text-body font-medium text-stone-800">{row.email}</p>
              {row.employee_name && (
                <p className="text-micro text-stone-500">
                  {row.employee_name}
                  {row.employee_staff_no ? ` · ${row.employee_staff_no}` : ''}
                </p>
              )}
            </div>
          </div>
        ),
      },
      {
        key: 'role',
        header: 'Role',
        sortValue: (row) => row.role,
        render: (row) => <Badge tone="brand">{humaniseRole(row.role)}</Badge>,
      },
      {
        key: 'status',
        header: 'Status',
        sortValue: (row) => (row.is_active ? 'Active' : 'Inactive'),
        render: (row) => (
          <StatusBadge status={row.is_active ? 'ACTIVE' : 'INACTIVE'} />
        ),
      },
      {
        key: 'created',
        header: 'Created',
        sortValue: (row) => row.created_at,
        render: (row) => <span className="tabular">{formatDate(row.created_at)}</span>,
        hideOnMobile: true,
      },
      {
        key: 'last_login',
        header: 'Last login',
        sortValue: (row) => row.last_login_at ?? '',
        render: (row) => (
          <span className="tabular">
            {row.last_login_at ? formatDateTime(row.last_login_at) : '—'}
          </span>
        ),
        hideOnMobile: true,
      },
      {
        key: 'actions',
        header: '',
        render: (row) => (
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              className="text-meta font-semibold text-brand-700 hover:text-brand-800"
              onClick={() => {
                setRoleUser(row)
                setRoleValue(row.role)
              }}
            >
              Role
            </button>
            <button
              type="button"
              className="text-meta font-semibold text-brand-700 hover:text-brand-800"
              onClick={() => {
                setResetUser(row)
                setNewPassword('')
                setResetError(null)
              }}
            >
              Reset password
            </button>
            <button
              type="button"
              className={`text-meta font-semibold ${row.is_active ? 'text-amber-600 hover:text-amber-700' : 'text-emerald-600 hover:text-emerald-700'}`}
              onClick={() => void toggleActive(row)}
            >
              {row.is_active ? 'Deactivate' : 'Activate'}
            </button>
          </div>
        ),
      },
    ],
    [],
  )

  return (
    <>
      <PageHeader
        title="Users & roles"
        description="Manage user accounts, reset passwords and review the role permission matrix."
        actions={
          <button type="button" className="btn-primary" onClick={openCreate}>
            New user
          </button>
        }
      />

      <DataTable
        rows={userPage?.items ?? []}
        columns={columns}
        rowKey={(row) => row.id}
        loading={loading}
        error={error}
        onRetry={reload}
        emptyTitle="No users found"
        emptyDescription="Try adjusting your search or filters."
        page={userPage?.page ?? page}
        size={userPage?.size ?? SIZE}
        total={userPage?.total ?? 0}
        onPageChange={setPage}
        toolbar={
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[12rem] flex-1">
              <input
                type="search"
                value={search}
                onChange={(event) => updateFilter(setSearch)(event.target.value)}
                placeholder="Search email or staff number…"
                aria-label="Search users"
                className="input py-1.5 text-meta"
              />
            </div>
            <select
              value={roleFilter}
              onChange={(event) => updateFilter(setRoleFilter)(event.target.value)}
              aria-label="Filter by role"
              className="input w-auto py-1.5 text-meta"
            >
              <option value="">All roles</option>
              {ROLES.map((role) => (
                <option key={role.value} value={role.value}>
                  {role.label}
                </option>
              ))}
            </select>
            <select
              value={activeFilter}
              onChange={(event) => updateFilter(setActiveFilter)(event.target.value)}
              aria-label="Filter by status"
              className="input w-auto py-1.5 text-meta"
            >
              <option value="">All statuses</option>
              <option value="true">Active</option>
              <option value="false">Inactive</option>
            </select>
          </div>
        }
      />

      <Section title="Role permissions">
        <DataState
          loading={matrixLoading}
          isEmpty={(roleMatrix?.roles.length ?? 0) === 0}
          emptyTitle="No role matrix"
          skeleton={<TableSkeleton rows={4} columns={3} />}
        >
          <div className="card overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full border-collapse">
                <thead className="border-b border-stone-200 bg-stone-50/60">
                  <tr>
                    <th className="th text-left">Role</th>
                    <th className="th text-left">Description</th>
                    <th className="th text-left">Permissions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {(roleMatrix?.roles ?? []).map((entry) => (
                    <tr key={entry.role}>
                      <td className="td">
                        <Badge tone="brand">{humaniseRole(entry.role)}</Badge>
                      </td>
                      <td className="td text-body text-stone-700">{entry.description}</td>
                      <td className="td">
                        <ul className="list-disc space-y-1 pl-4 text-meta text-stone-600">
                          {entry.permissions.map((permission, index) => (
                            <li key={index}>{permission}</li>
                          ))}
                        </ul>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </DataState>
      </Section>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New user"
        description="Create a login account and assign a role."
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setCreateOpen(false)}
              disabled={busy}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={submitCreate}
              disabled={busy}
            >
              {busy ? 'Creating…' : 'Create user'}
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
          <TextInput
            label="Email"
            type="email"
            required
            value={form.email}
            onChange={(event) => setForm((f) => ({ ...f, email: event.target.value }))}
          />
          <TextInput
            label="Password"
            type="password"
            required
            value={form.password}
            onChange={(event) => setForm((f) => ({ ...f, password: event.target.value }))}
          />
          <Select
            label="Role"
            required
            value={form.role}
            onChange={(event) => setForm((f) => ({ ...f, role: event.target.value }))}
            options={ROLES}
          />
          <TextInput
            label="Linked employee ID"
            type="number"
            hint="Optional. Links this account to an employee record."
            value={form.employee_id}
            onChange={(event) => setForm((f) => ({ ...f, employee_id: event.target.value }))}
          />
        </div>
      </Modal>

      <Modal
        open={!!resetUser}
        onClose={() => setResetUser(null)}
        title="Reset password"
        description={`Set a new password for ${resetUser?.email ?? ''}.`}
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setResetUser(null)}
              disabled={busy}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={submitReset}
              disabled={busy}
            >
              {busy ? 'Saving…' : 'Reset password'}
            </button>
          </>
        }
      >
        <div className="space-y-4">
          {resetError && (
            <p role="alert" className="text-meta text-red-600">
              {resetError}
            </p>
          )}
          <TextInput
            label="New password"
            type="password"
            required
            value={newPassword}
            onChange={(event) => setNewPassword(event.target.value)}
          />
        </div>
      </Modal>

      <Modal
        open={!!roleUser}
        onClose={() => setRoleUser(null)}
        title="Change role"
        description={`Update the role for ${roleUser?.email ?? ''}.`}
        footer={
          <>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setRoleUser(null)}
              disabled={busy}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={submitRoleChange}
              disabled={busy}
            >
              {busy ? 'Saving…' : 'Change role'}
            </button>
          </>
        }
      >
        <Select
          label="Role"
          value={roleValue}
          onChange={(event) => setRoleValue(event.target.value)}
          options={ROLES}
        />
      </Modal>

      <ConfirmDialog
        open={!!confirmDeactivate}
        onClose={() => setConfirmDeactivate(null)}
        onConfirm={confirmDeactivation}
        title="Deactivate user"
        message={`Deactivate ${confirmDeactivate?.email ?? ''}? They will no longer be able to sign in.`}
        confirmLabel="Deactivate"
        tone="danger"
        busy={busy}
      />
    </>
  )
}

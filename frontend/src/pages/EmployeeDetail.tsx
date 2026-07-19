import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import { PageHeader, Section } from '@/components/PageHeader'
import { Tabs } from '@/components/Tabs'
import type { TabItem } from '@/components/Tabs'
import { DataState, ErrorState, LoadingBlock } from '@/components/States'
import { Badge, StatusBadge } from '@/components/Badge'
import { Field } from '@/components/StatCard'
import { Modal } from '@/components/Modal'
import { TextInput, Select, MoneyInput, FileDropzone, Checkbox } from '@/components/FormField'
import { useToast } from '@/components/Toast'
import { useAuth } from '@/lib/auth'
import { useFetch, useAction, errorMessage } from '@/lib/useApi'
import { api, ApiError } from '@/lib/api'
import { describeExpiry, expiryTone, formatDate, formatMoney } from '@/lib/format'

interface EmployeeDetail {
  id: number
  staff_no: string
  first_name: string
  last_name: string
  full_name: string
  email: string
  phone: string | null
  masked_nric: string | null
  nric_fin?: string | null
  department_id: number | null
  department_name: string | null
  manager_id: number | null
  manager_name: string | null
  job_title: string
  employment_type: string
  status: string
  join_date: string
  probation_end_date: string | null
  contract_end_date: string | null
  exit_date: string | null
  work_pass_type: string
  work_pass_expiry: string | null
  basic_salary?: number
}

interface HistoryRow {
  id: number
  effective_date: string
  event_type: string
  job_title: string | null
  department_name: string | null
  salary: number | null
  remarks: string | null
}

interface DocumentRow {
  id: number
  doc_type: string
  file_name: string
  file_size_bytes: number
  uploaded_at: string
  expires_on: string | null
}

interface EmergencyContactRow {
  id: number
  name: string
  relationship_to_employee: string
  phone: string
  alternate_phone: string | null
  is_primary: boolean
}

interface QualificationRow {
  id: number
  qualification_name: string
  institution: string | null
  field_of_study: string | null
  year_obtained: number | null
}

interface CertificationRow {
  id: number
  certification_name: string
  issuing_body: string | null
  certificate_no: string | null
  issued_on: string | null
  expires_on: string | null
  is_mandatory: boolean
  days_to_expiry: number | null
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

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export default function EmployeeDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const toast = useToast()
  const { canSeeSensitive, hasRole } = useAuth()
  const canEdit = hasRole('ADMIN', 'HR_MANAGER', 'HR_EXEC')

  const [employee, setEmployee] = useState<EmployeeDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [tab, setTab] = useState('profile')

  const loadEmployee = useCallback(() => {
    if (!id) return
    setLoading(true)
    setNotFound(false)
    setLoadError(null)
    api
      .get<EmployeeDetail>(`/api/employees/${id}`)
      .then(setEmployee)
      .catch((caught: unknown) => {
        if (caught instanceof ApiError && caught.status === 404) setNotFound(true)
        else setLoadError(errorMessage(caught))
      })
      .finally(() => setLoading(false))
  }, [id])

  useEffect(() => {
    loadEmployee()
  }, [loadEmployee])

  const { data: departments } = useFetch<DepartmentOption[]>('/api/departments')

  const {
    data: history,
    loading: historyLoading,
    error: historyError,
    reload: reloadHistory,
  } = useFetch<HistoryRow[]>(tab === 'history' && id ? `/api/employees/${id}/history` : null)

  const {
    data: documents,
    loading: documentsLoading,
    error: documentsError,
    reload: reloadDocuments,
  } = useFetch<DocumentRow[]>(tab === 'documents' && id ? `/api/employees/${id}/documents` : null)

  const {
    data: contacts,
    loading: contactsLoading,
    error: contactsError,
    reload: reloadContacts,
  } = useFetch<EmergencyContactRow[]>(
    tab === 'emergency' && id ? `/api/employees/${id}/emergency-contacts` : null,
  )

  const {
    data: qualifications,
    loading: qualificationsLoading,
    error: qualificationsError,
    reload: reloadQualifications,
  } = useFetch<QualificationRow[]>(
    tab === 'quals' && id ? `/api/employees/${id}/qualifications` : null,
  )

  const {
    data: certifications,
    loading: certificationsLoading,
    error: certificationsError,
    reload: reloadCertifications,
  } = useFetch<CertificationRow[]>(
    tab === 'quals' && id ? `/api/employees/${id}/certifications` : null,
  )

  // --- Edit profile -----------------------------------------------------------------
  const [editOpen, setEditOpen] = useState(false)
  const [editForm, setEditForm] = useState<Record<string, string>>({})
  const [editError, setEditError] = useState<string | null>(null)
  const [runEdit, editBusy] = useAction()

  function openEdit() {
    if (!employee) return
    setEditForm({
      first_name: employee.first_name,
      last_name: employee.last_name,
      email: employee.email,
      phone: employee.phone ?? '',
      department_id: employee.department_id ? String(employee.department_id) : '',
      job_title: employee.job_title,
      employment_type: employee.employment_type,
      status: employee.status,
      work_pass_type: employee.work_pass_type,
      work_pass_expiry: employee.work_pass_expiry ?? '',
      probation_end_date: employee.probation_end_date ?? '',
      basic_salary_cents: String(employee.basic_salary ?? 0),
    })
    setEditError(null)
    setEditOpen(true)
  }

  async function submitEdit() {
    if (!id) return
    setEditError(null)
    try {
      await runEdit(() =>
        api.patch(`/api/employees/${id}`, {
          first_name: editForm.first_name,
          last_name: editForm.last_name,
          email: editForm.email,
          phone: editForm.phone || null,
          department_id: editForm.department_id ? Number(editForm.department_id) : null,
          job_title: editForm.job_title,
          employment_type: editForm.employment_type,
          status: editForm.status,
          work_pass_type: editForm.work_pass_type,
          work_pass_expiry: editForm.work_pass_expiry || null,
          probation_end_date: editForm.probation_end_date || null,
          ...(canSeeSensitive ? { basic_salary: Number(editForm.basic_salary_cents || 0) } : {}),
        }),
      )
      setEditOpen(false)
      toast.success('Employee updated.')
      loadEmployee()
    } catch (caught) {
      setEditError(errorMessage(caught))
      toast.error(errorMessage(caught))
    }
  }

  // --- Document upload --------------------------------------------------------------
  const [docType, setDocType] = useState('OTHER')
  const [runUpload, uploadBusy] = useAction()

  async function handleUpload(file: File) {
    if (!id) return
    try {
      await runUpload(() =>
        api.post(`/api/employees/${id}/documents`, {
          doc_type: docType,
          file_name: file.name,
          file_size_bytes: file.size,
        }),
      )
      toast.success('Document registered.')
      reloadDocuments()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  // --- Emergency contact add ---------------------------------------------------------
  const [contactModalOpen, setContactModalOpen] = useState(false)
  const [contactForm, setContactForm] = useState({
    name: '',
    relationship_to_employee: '',
    phone: '',
    alternate_phone: '',
    is_primary: false,
  })
  const [contactError, setContactError] = useState<string | null>(null)
  const [runContact, contactBusy] = useAction()

  async function submitContact() {
    if (!id) return
    setContactError(null)
    if (!contactForm.name || !contactForm.relationship_to_employee || !contactForm.phone) {
      setContactError('Name, relationship and phone are required.')
      return
    }
    try {
      await runContact(() =>
        api.post(`/api/employees/${id}/emergency-contacts`, {
          name: contactForm.name,
          relationship_to_employee: contactForm.relationship_to_employee,
          phone: contactForm.phone,
          alternate_phone: contactForm.alternate_phone || null,
          is_primary: contactForm.is_primary,
        }),
      )
      setContactModalOpen(false)
      setContactForm({ name: '', relationship_to_employee: '', phone: '', alternate_phone: '', is_primary: false })
      toast.success('Emergency contact added.')
      reloadContacts()
    } catch (caught) {
      setContactError(errorMessage(caught))
      toast.error(errorMessage(caught))
    }
  }

  // --- Qualification add --------------------------------------------------------------
  const [qualModalOpen, setQualModalOpen] = useState(false)
  const [qualForm, setQualForm] = useState({ qualification_name: '', institution: '', field_of_study: '', year_obtained: '' })
  const [qualError, setQualError] = useState<string | null>(null)
  const [runQual, qualBusy] = useAction()

  async function submitQualification() {
    if (!id) return
    setQualError(null)
    if (!qualForm.qualification_name) {
      setQualError('Qualification name is required.')
      return
    }
    try {
      await runQual(() =>
        api.post(`/api/employees/${id}/qualifications`, {
          qualification_name: qualForm.qualification_name,
          institution: qualForm.institution || null,
          field_of_study: qualForm.field_of_study || null,
          year_obtained: qualForm.year_obtained ? Number(qualForm.year_obtained) : null,
        }),
      )
      setQualModalOpen(false)
      setQualForm({ qualification_name: '', institution: '', field_of_study: '', year_obtained: '' })
      toast.success('Qualification added.')
      reloadQualifications()
    } catch (caught) {
      setQualError(errorMessage(caught))
      toast.error(errorMessage(caught))
    }
  }

  // --- Certification add --------------------------------------------------------------
  const [certModalOpen, setCertModalOpen] = useState(false)
  const [certForm, setCertForm] = useState({
    certification_name: '',
    issuing_body: '',
    certificate_no: '',
    issued_on: '',
    expires_on: '',
    is_mandatory: false,
  })
  const [certError, setCertError] = useState<string | null>(null)
  const [runCert, certBusy] = useAction()

  async function submitCertification() {
    if (!id) return
    setCertError(null)
    if (!certForm.certification_name) {
      setCertError('Certification name is required.')
      return
    }
    try {
      await runCert(() =>
        api.post(`/api/employees/${id}/certifications`, {
          certification_name: certForm.certification_name,
          issuing_body: certForm.issuing_body || null,
          certificate_no: certForm.certificate_no || null,
          issued_on: certForm.issued_on || null,
          expires_on: certForm.expires_on || null,
          is_mandatory: certForm.is_mandatory,
        }),
      )
      setCertModalOpen(false)
      setCertForm({
        certification_name: '',
        issuing_body: '',
        certificate_no: '',
        issued_on: '',
        expires_on: '',
        is_mandatory: false,
      })
      toast.success('Certification added.')
      reloadCertifications()
    } catch (caught) {
      setCertError(errorMessage(caught))
      toast.error(errorMessage(caught))
    }
  }

  const tabs: TabItem[] = [
    { key: 'profile', label: 'Profile' },
    { key: 'history', label: 'Employment History' },
    { key: 'documents', label: 'Documents' },
    { key: 'emergency', label: 'Emergency Contacts' },
    { key: 'quals', label: 'Qualifications & Certifications' },
  ]

  if (notFound) {
    return (
      <>
        <PageHeader title="Employee" breadcrumbs={[{ label: 'Employees', to: '/employees' }, { label: 'Not found' }]} />
        <ErrorState
          title="Employee not found"
          detail="This employee record does not exist or may have been removed."
          onRetry={() => navigate('/employees')}
        />
      </>
    )
  }

  if (loading) {
    return (
      <>
        <PageHeader title="Employee" />
        <LoadingBlock label="Loading employee" />
      </>
    )
  }

  if (loadError || !employee) {
    return (
      <>
        <PageHeader title="Employee" />
        <ErrorState detail={loadError ?? 'Unable to load this employee'} onRetry={loadEmployee} />
      </>
    )
  }

  const nricLabel = employee.nric_fin ? 'NRIC / FIN' : 'NRIC / FIN (masked)'
  const nricValue = employee.nric_fin ?? employee.masked_nric ?? '—'

  return (
    <>
      <PageHeader
        title={employee.full_name}
        description={`${employee.staff_no} · ${employee.job_title}`}
        breadcrumbs={[{ label: 'Employees', to: '/employees' }, { label: employee.full_name }]}
        actions={
          canEdit && (
            <button type="button" className="btn-primary" onClick={openEdit}>
              Edit
            </button>
          )
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-2">
        <StatusBadge status={employee.status} />
        <Badge tone="neutral">{employee.department_name ?? 'Unassigned'}</Badge>
        <Badge tone="neutral">{employee.work_pass_type}</Badge>
      </div>

      <Tabs tabs={tabs} active={tab} onChange={setTab} />

      <div className="mt-5">
        {tab === 'profile' && (
          <Section>
            <div className="card p-5">
              <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3">
                <Field label="Full name">{employee.full_name}</Field>
                <Field label="Email">{employee.email}</Field>
                <Field label="Phone">{employee.phone ?? '—'}</Field>
                <Field label={nricLabel}>{nricValue}</Field>
                <Field label="Department">{employee.department_name ?? '—'}</Field>
                <Field label="Manager">{employee.manager_name ?? '—'}</Field>
                <Field label="Job title">{employee.job_title}</Field>
                <Field label="Employment type">
                  {EMPLOYMENT_TYPES.find((t) => t.value === employee.employment_type)?.label ??
                    employee.employment_type}
                </Field>
                <Field label="Status">{employee.status}</Field>
                <Field label="Join date">{formatDate(employee.join_date)}</Field>
                <Field label="Probation ends">{formatDate(employee.probation_end_date)}</Field>
                <Field label="Contract ends">{formatDate(employee.contract_end_date)}</Field>
                <Field label="Work pass">{employee.work_pass_type}</Field>
                <Field label="Work pass expiry">{formatDate(employee.work_pass_expiry)}</Field>
                <Field label="Basic salary">
                  {employee.basic_salary !== undefined
                    ? formatMoney(employee.basic_salary)
                    : canSeeSensitive
                      ? '—'
                      : 'Not visible to your role'}
                </Field>
              </dl>
            </div>
          </Section>
        )}

        {tab === 'history' && (
          <Section>
            <div className="card overflow-hidden">
              <DataState
                loading={historyLoading}
                error={historyError}
                isEmpty={(history ?? []).length === 0}
                onRetry={reloadHistory}
                emptyTitle="No employment history yet"
              >
                <ul className="divide-y divide-stone-100">
                  {(history ?? []).map((row) => (
                    <li key={row.id} className="px-4 py-3">
                      <div className="flex items-center justify-between gap-3">
                        <p className="text-meta font-semibold text-stone-800">{row.event_type}</p>
                        <span className="tabular text-micro text-stone-400">{formatDate(row.effective_date)}</span>
                      </div>
                      <p className="mt-0.5 text-meta text-stone-500">
                        {[row.job_title, row.department_name].filter(Boolean).join(' · ') || '—'}
                        {row.salary !== null && row.salary !== undefined ? ` · ${formatMoney(row.salary)}` : ''}
                      </p>
                      {row.remarks && <p className="mt-0.5 text-micro text-stone-400">{row.remarks}</p>}
                    </li>
                  ))}
                </ul>
              </DataState>
            </div>
          </Section>
        )}

        {tab === 'documents' && (
          <Section>
            <div className="mb-4 flex flex-wrap items-end gap-3">
              <div className="w-48">
                <Select
                  label="New document type"
                  value={docType}
                  onChange={(event) => setDocType(event.target.value)}
                  options={[
                    { value: 'NRIC_COPY', label: 'NRIC copy' },
                    { value: 'WORK_PASS', label: 'Work pass' },
                    { value: 'CONTRACT', label: 'Contract' },
                    { value: 'CERTIFICATE', label: 'Certificate' },
                    { value: 'OTHER', label: 'Other' },
                  ]}
                />
              </div>
              <div className="flex-1 min-w-[16rem]">
                <FileDropzone label={uploadBusy ? 'Uploading…' : 'Upload a document'} onFile={handleUpload} />
              </div>
            </div>
            <div className="card overflow-hidden">
              <DataState
                loading={documentsLoading}
                error={documentsError}
                isEmpty={(documents ?? []).length === 0}
                onRetry={reloadDocuments}
                emptyTitle="No documents on file"
              >
                <ul className="divide-y divide-stone-100">
                  {(documents ?? []).map((doc) => (
                    <li key={doc.id} className="flex items-center justify-between gap-3 px-4 py-3">
                      <div className="min-w-0">
                        <p className="truncate text-meta font-semibold text-stone-800">{doc.file_name}</p>
                        <p className="text-micro text-stone-500">
                          {doc.doc_type} · {formatBytes(doc.file_size_bytes)} · {formatDate(doc.uploaded_at)}
                        </p>
                      </div>
                      {doc.expires_on && (
                        <Badge tone={expiryToneFromDate(doc.expires_on)}>Expires {formatDate(doc.expires_on)}</Badge>
                      )}
                    </li>
                  ))}
                </ul>
              </DataState>
            </div>
          </Section>
        )}

        {tab === 'emergency' && (
          <Section
            actions={
              <button type="button" className="btn-secondary" onClick={() => setContactModalOpen(true)}>
                Add contact
              </button>
            }
          >
            <div className="card overflow-hidden">
              <DataState
                loading={contactsLoading}
                error={contactsError}
                isEmpty={(contacts ?? []).length === 0}
                onRetry={reloadContacts}
                emptyTitle="No emergency contacts on file"
              >
                <ul className="divide-y divide-stone-100">
                  {(contacts ?? []).map((contact) => (
                    <li key={contact.id} className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <p className="text-meta font-semibold text-stone-800">{contact.name}</p>
                        {contact.is_primary && <Badge tone="brand">Primary</Badge>}
                      </div>
                      <p className="mt-0.5 text-meta text-stone-500">
                        {contact.relationship_to_employee} · {contact.phone}
                        {contact.alternate_phone ? ` / ${contact.alternate_phone}` : ''}
                      </p>
                    </li>
                  ))}
                </ul>
              </DataState>
            </div>
          </Section>
        )}

        {tab === 'quals' && (
          <div className="space-y-6">
            <Section
              title="Qualifications"
              actions={
                <button type="button" className="btn-secondary" onClick={() => setQualModalOpen(true)}>
                  Add qualification
                </button>
              }
            >
              <div className="card overflow-hidden">
                <DataState
                  loading={qualificationsLoading}
                  error={qualificationsError}
                  isEmpty={(qualifications ?? []).length === 0}
                  onRetry={reloadQualifications}
                  emptyTitle="No qualifications on file"
                >
                  <ul className="divide-y divide-stone-100">
                    {(qualifications ?? []).map((qual) => (
                      <li key={qual.id} className="px-4 py-3">
                        <p className="text-meta font-semibold text-stone-800">{qual.qualification_name}</p>
                        <p className="mt-0.5 text-meta text-stone-500">
                          {[qual.institution, qual.field_of_study, qual.year_obtained ? String(qual.year_obtained) : null]
                            .filter(Boolean)
                            .join(' · ') || '—'}
                        </p>
                      </li>
                    ))}
                  </ul>
                </DataState>
              </div>
            </Section>

            <Section
              title="Certifications"
              actions={
                <button type="button" className="btn-secondary" onClick={() => setCertModalOpen(true)}>
                  Add certification
                </button>
              }
            >
              <div className="card overflow-hidden">
                <DataState
                  loading={certificationsLoading}
                  error={certificationsError}
                  isEmpty={(certifications ?? []).length === 0}
                  onRetry={reloadCertifications}
                  emptyTitle="No certifications on file"
                >
                  <ul className="divide-y divide-stone-100">
                    {(certifications ?? []).map((cert) => (
                      <li key={cert.id} className="flex items-center justify-between gap-3 px-4 py-3">
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <p className="truncate text-meta font-semibold text-stone-800">{cert.certification_name}</p>
                            {cert.is_mandatory && <Badge tone="brand">Mandatory</Badge>}
                          </div>
                          <p className="mt-0.5 text-meta text-stone-500">
                            {[cert.issuing_body, cert.certificate_no].filter(Boolean).join(' · ') || '—'}
                          </p>
                        </div>
                        {cert.expires_on && (
                          <Badge tone={expiryTone(cert.days_to_expiry)}>{describeExpiry(cert.days_to_expiry)}</Badge>
                        )}
                      </li>
                    ))}
                  </ul>
                </DataState>
              </div>
            </Section>
          </div>
        )}
      </div>

      {/* Edit profile */}
      <Modal
        open={editOpen}
        onClose={() => setEditOpen(false)}
        title="Edit employee"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setEditOpen(false)} disabled={editBusy}>
              Cancel
            </button>
            <button type="button" className="btn-primary" onClick={submitEdit} disabled={editBusy}>
              {editBusy ? 'Saving…' : 'Save changes'}
            </button>
          </>
        }
      >
        <div className="space-y-4">
          {editError && (
            <p role="alert" className="text-meta text-red-600">
              {editError}
            </p>
          )}
          <div className="grid grid-cols-2 gap-3">
            <TextInput
              label="First name"
              required
              value={editForm.first_name ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, first_name: event.target.value }))}
            />
            <TextInput
              label="Last name"
              required
              value={editForm.last_name ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, last_name: event.target.value }))}
            />
            <TextInput
              label="Email"
              type="email"
              required
              value={editForm.email ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, email: event.target.value }))}
            />
            <TextInput
              label="Phone"
              value={editForm.phone ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, phone: event.target.value }))}
            />
            <Select
              label="Department"
              value={editForm.department_id ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, department_id: event.target.value }))}
              placeholder="Unassigned"
              options={(departments ?? []).map((department) => ({ value: department.id, label: department.name }))}
            />
            <TextInput
              label="Job title"
              value={editForm.job_title ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, job_title: event.target.value }))}
            />
            <Select
              label="Employment type"
              value={editForm.employment_type ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, employment_type: event.target.value }))}
              options={EMPLOYMENT_TYPES}
            />
            <Select
              label="Status"
              value={editForm.status ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, status: event.target.value }))}
              options={EMPLOYEE_STATUSES}
            />
            <Select
              label="Work pass"
              value={editForm.work_pass_type ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, work_pass_type: event.target.value }))}
              options={WORK_PASS_TYPES}
            />
            <TextInput
              label="Work pass expiry"
              type="date"
              value={editForm.work_pass_expiry ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, work_pass_expiry: event.target.value }))}
            />
            <TextInput
              label="Probation ends"
              type="date"
              value={editForm.probation_end_date ?? ''}
              onChange={(event) => setEditForm((f) => ({ ...f, probation_end_date: event.target.value }))}
            />
            {canSeeSensitive && (
              <MoneyInput
                label="Basic salary"
                valueCents={Number(editForm.basic_salary_cents ?? 0)}
                onChangeCents={(cents) => setEditForm((f) => ({ ...f, basic_salary_cents: String(cents) }))}
              />
            )}
          </div>
        </div>
      </Modal>

      {/* Add emergency contact */}
      <Modal
        open={contactModalOpen}
        onClose={() => setContactModalOpen(false)}
        title="Add emergency contact"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setContactModalOpen(false)} disabled={contactBusy}>
              Cancel
            </button>
            <button type="button" className="btn-primary" onClick={submitContact} disabled={contactBusy}>
              {contactBusy ? 'Saving…' : 'Add contact'}
            </button>
          </>
        }
      >
        <div className="space-y-3">
          {contactError && (
            <p role="alert" className="text-meta text-red-600">
              {contactError}
            </p>
          )}
          <TextInput
            label="Name"
            required
            value={contactForm.name}
            onChange={(event) => setContactForm((f) => ({ ...f, name: event.target.value }))}
          />
          <TextInput
            label="Relationship"
            required
            value={contactForm.relationship_to_employee}
            onChange={(event) => setContactForm((f) => ({ ...f, relationship_to_employee: event.target.value }))}
          />
          <TextInput
            label="Phone"
            required
            value={contactForm.phone}
            onChange={(event) => setContactForm((f) => ({ ...f, phone: event.target.value }))}
          />
          <TextInput
            label="Alternate phone"
            value={contactForm.alternate_phone}
            onChange={(event) => setContactForm((f) => ({ ...f, alternate_phone: event.target.value }))}
          />
          <Checkbox
            label="Primary contact"
            checked={contactForm.is_primary}
            onChange={(checked) => setContactForm((f) => ({ ...f, is_primary: checked }))}
          />
        </div>
      </Modal>

      {/* Add qualification */}
      <Modal
        open={qualModalOpen}
        onClose={() => setQualModalOpen(false)}
        title="Add qualification"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setQualModalOpen(false)} disabled={qualBusy}>
              Cancel
            </button>
            <button type="button" className="btn-primary" onClick={submitQualification} disabled={qualBusy}>
              {qualBusy ? 'Saving…' : 'Add qualification'}
            </button>
          </>
        }
      >
        <div className="space-y-3">
          {qualError && (
            <p role="alert" className="text-meta text-red-600">
              {qualError}
            </p>
          )}
          <TextInput
            label="Qualification"
            required
            value={qualForm.qualification_name}
            onChange={(event) => setQualForm((f) => ({ ...f, qualification_name: event.target.value }))}
          />
          <TextInput
            label="Institution"
            value={qualForm.institution}
            onChange={(event) => setQualForm((f) => ({ ...f, institution: event.target.value }))}
          />
          <TextInput
            label="Field of study"
            value={qualForm.field_of_study}
            onChange={(event) => setQualForm((f) => ({ ...f, field_of_study: event.target.value }))}
          />
          <TextInput
            label="Year obtained"
            type="number"
            value={qualForm.year_obtained}
            onChange={(event) => setQualForm((f) => ({ ...f, year_obtained: event.target.value }))}
          />
        </div>
      </Modal>

      {/* Add certification */}
      <Modal
        open={certModalOpen}
        onClose={() => setCertModalOpen(false)}
        title="Add certification"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setCertModalOpen(false)} disabled={certBusy}>
              Cancel
            </button>
            <button type="button" className="btn-primary" onClick={submitCertification} disabled={certBusy}>
              {certBusy ? 'Saving…' : 'Add certification'}
            </button>
          </>
        }
      >
        <div className="space-y-3">
          {certError && (
            <p role="alert" className="text-meta text-red-600">
              {certError}
            </p>
          )}
          <TextInput
            label="Certification"
            required
            value={certForm.certification_name}
            onChange={(event) => setCertForm((f) => ({ ...f, certification_name: event.target.value }))}
          />
          <TextInput
            label="Issuing body"
            value={certForm.issuing_body}
            onChange={(event) => setCertForm((f) => ({ ...f, issuing_body: event.target.value }))}
          />
          <TextInput
            label="Certificate number"
            value={certForm.certificate_no}
            onChange={(event) => setCertForm((f) => ({ ...f, certificate_no: event.target.value }))}
          />
          <TextInput
            label="Issued on"
            type="date"
            value={certForm.issued_on}
            onChange={(event) => setCertForm((f) => ({ ...f, issued_on: event.target.value }))}
          />
          <TextInput
            label="Expires on"
            type="date"
            value={certForm.expires_on}
            onChange={(event) => setCertForm((f) => ({ ...f, expires_on: event.target.value }))}
          />
          <Checkbox
            label="Mandatory"
            checked={certForm.is_mandatory}
            onChange={(checked) => setCertForm((f) => ({ ...f, is_mandatory: checked }))}
          />
        </div>
      </Modal>
    </>
  )
}

function expiryToneFromDate(iso: string): 'danger' | 'warning' | 'success' {
  const days = Math.floor((new Date(iso).getTime() - Date.now()) / (1000 * 60 * 60 * 24))
  return expiryTone(days)
}

import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { StatusBadge } from '@/components/Badge'
import type { Column } from '@/components/DataTable'
import { DataTable } from '@/components/DataTable'
import { MoneyInput, Select, TextArea, TextInput } from '@/components/FormField'
import { Modal } from '@/components/Modal'
import { PageHeader, Section } from '@/components/PageHeader'
import { SegmentedControl } from '@/components/Tabs'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { formatDate, formatMoney } from '@/lib/format'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'

interface ClaimType {
  id: number
  name: string
  code: string
  annual_cap: number
  requires_receipt: boolean
}

interface Claim {
  id: number
  employee_id: number
  employee_name: string
  claim_type_id: number
  claim_type_name: string
  claim_date: string
  amount: number
  description: string
  receipt_reference: string | null
  status: string
  approver_name: string | null
  decision_reason: string | null
  created_at: string
}

export default function Claims() {
  const { user, hasRole } = useAuth()
  const toast = useToast()
  const canApprove = hasRole('MANAGER', 'HR_MANAGER', 'HR_EXEC', 'ADMIN')

  const [tab, setTab] = useState<'mine' | 'approvals'>('mine')
  const [submitOpen, setSubmitOpen] = useState(false)
  const [decision, setDecision] = useState<{ claim: Claim; action: 'approve' | 'reject' } | null>(null)
  const [decisionReason, setDecisionReason] = useState('')
  const [run, busy] = useAction()

  const [claimTypeId, setClaimTypeId] = useState('')
  const [amountCents, setAmountCents] = useState(0)
  const [claimDate, setClaimDate] = useState('')
  const [description, setDescription] = useState('')
  const [receiptReference, setReceiptReference] = useState('')
  const [formError, setFormError] = useState<string | null>(null)

  const { data: typesPage } = useFetch<Page<ClaimType>>('/api/claims/types?size=200')
  const claimTypes = typesPage?.items ?? []

  const {
    data: myClaims,
    loading: myLoading,
    error: myError,
    reload: reloadMine,
  } = useFetch<Claim[]>('/api/claims/me')

  const {
    data: allClaimsPage,
    loading: allLoading,
    error: allError,
    reload: reloadAll,
  } = useFetch<Page<Claim>>(canApprove ? '/api/claims?size=200' : null)

  const approvalsQueue = useMemo(
    () => (allClaimsPage?.items ?? []).filter((claim) => claim.status === 'PENDING' && claim.employee_id !== user?.employee_id),
    [allClaimsPage, user],
  )

  function reloadBoth() {
    reloadMine()
    if (canApprove) reloadAll()
  }

  function openSubmit() {
    setClaimTypeId('')
    setAmountCents(0)
    setClaimDate('')
    setDescription('')
    setReceiptReference('')
    setFormError(null)
    setSubmitOpen(true)
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setFormError(null)
    if (!claimTypeId || !claimDate || !description.trim()) {
      setFormError('Claim type, date and description are required.')
      return
    }
    if (amountCents <= 0) {
      setFormError('Amount must be greater than zero.')
      return
    }
    try {
      await run(() =>
        api.post('/api/claims', {
          claim_type_id: Number(claimTypeId),
          claim_date: claimDate,
          amount: amountCents,
          description: description.trim(),
          receipt_reference: receiptReference.trim() || null,
        }),
      )
      toast.success('Claim submitted')
      setSubmitOpen(false)
      reloadBoth()
    } catch (caught) {
      setFormError(errorMessage(caught))
    }
  }

  async function submitDecision() {
    if (!decision) return
    try {
      await run(() =>
        api.post(`/api/claims/${decision.claim.id}/${decision.action}`, {
          reason: decisionReason.trim() || null,
        }),
      )
      toast.success(decision.action === 'approve' ? 'Claim approved' : 'Claim rejected')
      setDecision(null)
      setDecisionReason('')
      reloadBoth()
    } catch (caught) {
      toast.error(errorMessage(caught))
    }
  }

  const myColumns: Column<Claim>[] = [
    { key: 'type', header: 'Type', sortValue: (row) => row.claim_type_name, render: (row) => row.claim_type_name },
    {
      key: 'date',
      header: 'Date',
      sortValue: (row) => row.claim_date,
      render: (row) => formatDate(row.claim_date),
    },
    {
      key: 'amount',
      header: 'Amount',
      align: 'right',
      sortValue: (row) => row.amount,
      render: (row) => <span className="tabular font-medium">{formatMoney(row.amount)}</span>,
    },
    { key: 'description', header: 'Description', hideOnMobile: true, render: (row) => row.description },
    { key: 'status', header: 'Status', sortValue: (row) => row.status, render: (row) => <StatusBadge status={row.status} /> },
    {
      key: 'reason',
      header: 'Decision reason',
      hideOnMobile: true,
      render: (row) => row.decision_reason ?? 'â€”',
    },
  ]

  const approvalColumns: Column<Claim>[] = [
    { key: 'employee', header: 'Employee', sortValue: (row) => row.employee_name, render: (row) => row.employee_name },
    { key: 'type', header: 'Type', sortValue: (row) => row.claim_type_name, render: (row) => row.claim_type_name },
    { key: 'date', header: 'Date', sortValue: (row) => row.claim_date, render: (row) => formatDate(row.claim_date) },
    {
      key: 'amount',
      header: 'Amount',
      align: 'right',
      sortValue: (row) => row.amount,
      render: (row) => <span className="tabular font-medium">{formatMoney(row.amount)}</span>,
    },
    { key: 'description', header: 'Description', hideOnMobile: true, render: (row) => row.description },
    {
      key: 'actions',
      header: '',
      align: 'right',
      render: (row) => (
        <div className="flex justify-end gap-1.5" onClick={(event) => event.stopPropagation()}>
          <button
            type="button"
            className="btn-secondary px-2.5 py-1"
            onClick={() => {
              setDecision({ claim: row, action: 'reject' })
              setDecisionReason('')
            }}
          >
            Reject
          </button>
          <button
            type="button"
            className="btn-primary px-2.5 py-1"
            onClick={() => {
              setDecision({ claim: row, action: 'approve' })
              setDecisionReason('')
            }}
          >
            Approve
          </button>
        </div>
      ),
    },
  ]

  return (
    <>
      <PageHeader
        title="Claims"
        description="Submit expense claims and, if you approve claims, review the queue awaiting your decision."
        actions={
          <button type="button" className="btn-primary" onClick={openSubmit}>
            Submit a claim
          </button>
        }
      />

      {canApprove ? (
        <div className="mb-4">
          <SegmentedControl
            value={tab}
            onChange={(value) => setTab(value as 'mine' | 'approvals')}
            options={[
              { value: 'mine', label: 'My claims' },
              { value: 'approvals', label: `Approvals queue${approvalsQueue.length > 0 ? ` (${approvalsQueue.length})` : ''}` },
            ]}
          />
        </div>
      ) : null}

      {tab === 'mine' || !canApprove ? (
        <Section title="My claims">
          <DataTable
            rows={myClaims ?? []}
            columns={myColumns}
            rowKey={(row) => row.id}
            loading={myLoading}
            error={myError}
            onRetry={reloadMine}
            emptyTitle="No claims yet"
            emptyDescription="Submit a claim using the button above."
          />
        </Section>
      ) : (
        <Section title="Approvals queue">
          <DataTable
            rows={approvalsQueue}
            columns={approvalColumns}
            rowKey={(row) => row.id}
            loading={allLoading}
            error={allError}
            onRetry={reloadAll}
            emptyTitle="Nothing awaiting your decision"
            emptyDescription="Pending claims from your team will appear here."
          />
        </Section>
      )}

      <Modal
        open={submitOpen}
        onClose={() => setSubmitOpen(false)}
        title="Submit a claim"
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setSubmitOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" form="submit-claim-form" className="btn-primary" disabled={busy}>
              {busy ? 'Submittingâ€¦' : 'Submit claim'}
            </button>
          </>
        }
      >
        <form id="submit-claim-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
          <Select
            label="Claim type"
            required
            placeholder="Choose a claim type"
            value={claimTypeId}
            onChange={(event) => setClaimTypeId(event.target.value)}
            options={claimTypes.map((type) => ({
              value: type.id,
              label: type.annual_cap > 0 ? `${type.name} (cap ${formatMoney(type.annual_cap)}/yr)` : type.name,
            }))}
          />
          <MoneyInput label="Amount" required valueCents={amountCents} onChangeCents={setAmountCents} />
          <TextInput
            label="Claim date"
            type="date"
            required
            value={claimDate}
            onChange={(event) => setClaimDate(event.target.value)}
          />
          <TextArea
            label="Description"
            required
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            maxLength={300}
          />
          <TextInput
            label="Receipt reference"
            hint="Optional â€” a receipt number or reference the finance team can trace."
            value={receiptReference}
            onChange={(event) => setReceiptReference(event.target.value)}
          />
          {formError && (
            <p className="text-meta text-red-600" role="alert">
              {formError}
            </p>
          )}
        </form>
      </Modal>

      <Modal
        open={decision !== null}
        onClose={() => setDecision(null)}
        title={decision?.action === 'approve' ? 'Approve claim' : 'Reject claim'}
        description={decision ? `${decision.claim.employee_name} â€” ${formatMoney(decision.claim.amount)}` : undefined}
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setDecision(null)} disabled={busy}>
              Cancel
            </button>
            <button
              type="button"
              className={decision?.action === 'approve' ? 'btn-primary' : 'btn-danger'}
              onClick={submitDecision}
              disabled={busy}
            >
              {busy ? 'Workingâ€¦' : decision?.action === 'approve' ? 'Approve' : 'Reject'}
            </button>
          </>
        }
      >
        <TextArea
          label="Reason"
          hint={decision?.action === 'reject' ? 'Explain why so the employee understands the decision.' : 'Optional note'}
          value={decisionReason}
          onChange={(event) => setDecisionReason(event.target.value)}
        />
      </Modal>
    </>
  )
}

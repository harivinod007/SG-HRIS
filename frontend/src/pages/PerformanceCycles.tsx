import { useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import { PageHeader, Section } from '@/components/PageHeader'
import { Badge } from '@/components/Badge'
import { DataState } from '@/components/States'
import { Modal } from '@/components/Modal'
import { Select, TextInput } from '@/components/FormField'
import { useToast } from '@/components/Toast'
import { api } from '@/lib/api'
import { errorMessage, useAction, useFetch } from '@/lib/useApi'
import type { Page } from '@/lib/api'
import { formatDate, humanise } from '@/lib/format'

type CycleType = 'CONFIRMATION' | 'MID_YEAR' | 'YEAR_END'

const CYCLE_TYPE_ORDER: CycleType[] = ['CONFIRMATION', 'MID_YEAR', 'YEAR_END']

interface PerformanceCycle {
  id: number
  name: string
  cycle_type: CycleType
  year: number
  opens_on: string
  closes_on: string
  is_open: boolean
}

interface ReviewMini {
  id: number
  state: string
}

interface Participation {
  total: number
  finalised: number
}

interface LaunchForm {
  name: string
  cycle_type: CycleType
  year: string
  opens_on: string
  closes_on: string
}

const EMPTY_FORM: LaunchForm = {
  name: '',
  cycle_type: 'CONFIRMATION',
  year: String(new Date().getFullYear()),
  opens_on: '',
  closes_on: '',
}

export default function PerformanceCycles() {
  const { data, loading, error, reload } = useFetch<Page<PerformanceCycle>>(
    '/api/performance/cycles?size=200',
  )
  const toast = useToast()
  const [run, busy] = useAction()
  const [modalOpen, setModalOpen] = useState(false)
  const [form, setForm] = useState<LaunchForm>(EMPTY_FORM)
  const [formError, setFormError] = useState<string | null>(null)
  const [participation, setParticipation] = useState<Record<number, Participation>>({})

  const cycles = useMemo(() => data?.items ?? [], [data])

  // Participation (reviews finalised / reviews total) is not part of the cycle payload —
  // fetch it per cycle once the cycle list has loaded, so each card can show real progress.
  useEffect(() => {
    if (cycles.length === 0) return
    let cancelled = false

    Promise.all(
      cycles.map((cycle) =>
        api
          .get<Page<ReviewMini>>('/api/performance/reviews', {
            performance_cycle_id: cycle.id,
            size: 200,
          })
          .then((page) => [cycle.id, page] as const)
          .catch(() => [cycle.id, null] as const),
      ),
    ).then((results) => {
      if (cancelled) return
      const next: Record<number, Participation> = {}
      for (const [cycleId, page] of results) {
        if (!page) continue
        next[cycleId] = {
          total: page.total,
          finalised: page.items.filter((review) => review.state === 'FINALISED').length,
        }
      }
      setParticipation(next)
    })

    return () => {
      cancelled = true
    }
  }, [cycles])

  const grouped = useMemo(() => {
    const map = new Map<CycleType, PerformanceCycle[]>()
    for (const type of CYCLE_TYPE_ORDER) map.set(type, [])
    for (const cycle of cycles) {
      const bucket = map.get(cycle.cycle_type)
      if (bucket) bucket.push(cycle)
      else map.set(cycle.cycle_type, [cycle])
    }
    return map
  }, [cycles])

  function openModal() {
    setForm(EMPTY_FORM)
    setFormError(null)
    setModalOpen(true)
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setFormError(null)
    try {
      await run(() =>
        api.post('/api/performance/cycles', {
          name: form.name,
          cycle_type: form.cycle_type,
          year: Number(form.year),
          opens_on: form.opens_on,
          closes_on: form.closes_on,
        }),
      )
      toast.success(`${form.name} launched`)
      setModalOpen(false)
      reload()
    } catch (caught) {
      setFormError(errorMessage(caught))
    }
  }

  return (
    <>
      <PageHeader
        title="Performance cycles"
        description="Confirmation, mid-year and year-end review windows across the organisation."
        actions={
          <button type="button" className="btn-primary" onClick={openModal}>
            Launch cycle
          </button>
        }
      />

      <DataState
        loading={loading}
        error={error}
        onRetry={reload}
        isEmpty={cycles.length === 0}
        emptyTitle="No performance cycles yet"
        emptyDescription="Launch the first cycle to start collecting reviews."
        emptyAction={
          <button type="button" className="btn-primary" onClick={openModal}>
            Launch cycle
          </button>
        }
      >
        {CYCLE_TYPE_ORDER.filter((type) => (grouped.get(type) ?? []).length > 0).map((type) => (
          <Section key={type} title={humanise(type)} description={`${(grouped.get(type) ?? []).length} cycle(s)`}>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {(grouped.get(type) ?? []).map((cycle) => {
                const stats = participation[cycle.id]
                return (
                  <div key={cycle.id} className="card flex flex-col gap-3 p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate text-heading text-stone-900">{cycle.name}</p>
                        <p className="mt-0.5 text-meta text-stone-500">{cycle.year}</p>
                      </div>
                      <Badge tone={cycle.is_open ? 'success' : 'neutral'}>
                        {cycle.is_open ? 'Open' : 'Closed'}
                      </Badge>
                    </div>

                    <p className="tabular text-meta text-stone-600">
                      {formatDate(cycle.opens_on)} &rarr; {formatDate(cycle.closes_on)}
                    </p>

                    <div className="mt-1">
                      <div className="mb-1 flex items-center justify-between text-micro font-semibold uppercase text-stone-500">
                        <span>Finalised reviews</span>
                        <span className="tabular">
                          {stats ? `${stats.finalised} / ${stats.total}` : '—'}
                        </span>
                      </div>
                      <div className="h-2 overflow-hidden rounded-full bg-stone-100">
                        <div
                          className="h-full rounded-full bg-brand-500"
                          style={{
                            width: `${
                              stats && stats.total > 0
                                ? Math.round((stats.finalised / stats.total) * 100)
                                : 0
                            }%`,
                          }}
                        />
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          </Section>
        ))}
      </DataState>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Launch a performance cycle"
        description="Opens a new review window. Employees and managers can begin once it starts."
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" form="launch-cycle-form" className="btn-primary" disabled={busy}>
              {busy ? 'Launching…' : 'Launch cycle'}
            </button>
          </>
        }
      >
        <form id="launch-cycle-form" className="flex flex-col gap-4" onSubmit={submit}>
          {formError && (
            <p className="rounded-lg bg-red-50 px-3 py-2 text-meta text-red-700" role="alert">
              {formError}
            </p>
          )}
          <TextInput
            label="Cycle name"
            required
            value={form.name}
            onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
          />
          <div className="grid grid-cols-2 gap-3">
            <Select
              label="Type"
              required
              options={CYCLE_TYPE_ORDER.map((type) => ({ value: type, label: humanise(type) }))}
              value={form.cycle_type}
              onChange={(event) =>
                setForm((current) => ({ ...current, cycle_type: event.target.value as CycleType }))
              }
            />
            <TextInput
              label="Year"
              type="number"
              required
              value={form.year}
              onChange={(event) => setForm((current) => ({ ...current, year: event.target.value }))}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <TextInput
              label="Opens on"
              type="date"
              required
              value={form.opens_on}
              onChange={(event) => setForm((current) => ({ ...current, opens_on: event.target.value }))}
            />
            <TextInput
              label="Closes on"
              type="date"
              required
              value={form.closes_on}
              onChange={(event) => setForm((current) => ({ ...current, closes_on: event.target.value }))}
            />
          </div>
        </form>
      </Modal>
    </>
  )
}

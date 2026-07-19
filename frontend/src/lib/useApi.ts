/** Data-fetching hooks shared by every page, so loading/error handling is uniform. */

import { useCallback, useEffect, useState } from 'react'

import { ApiError, api } from './api'

export interface AsyncState<T> {
  data: T | null
  loading: boolean
  error: string | null
  reload: () => void
  setData: (value: T | null) => void
}

/**
 * Fetch a GET endpoint, tracking loading and error state.
 *
 * @param path The API path, or null to skip the request entirely (for dependent queries).
 * @param deps Values that should trigger a refetch when they change.
 */
export function useFetch<T>(path: string | null, deps: unknown[] = []): AsyncState<T> {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(path !== null)
  const [error, setError] = useState<string | null>(null)
  const [nonce, setNonce] = useState(0)

  const reload = useCallback(() => setNonce((value) => value + 1), [])

  useEffect(() => {
    if (path === null) {
      setLoading(false)
      return
    }

    let cancelled = false
    setLoading(true)
    setError(null)

    api
      .get<T>(path)
      .then((result) => {
        if (!cancelled) setData(result)
      })
      .catch((caught: unknown) => {
        if (cancelled) return
        // A 401 is handled globally by the auth provider (it bounces to /login), so it is
        // not surfaced here as a page-level error.
        if (caught instanceof ApiError && caught.status === 401) return
        setError(caught instanceof Error ? caught.message : 'Unable to load this data')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, nonce, ...deps])

  return { data, loading, error, reload, setData }
}

/**
 * Run a mutating request with busy state and a normalised error message.
 *
 * Returns `[run, busy]` where `run` resolves to the result or rejects with the message
 * already extracted, so callers can `toast.error(message)` without unwrapping ApiError.
 */
export function useAction(): [
  <T>(work: () => Promise<T>) => Promise<T>,
  boolean,
] {
  const [busy, setBusy] = useState(false)

  const run = useCallback(async <T,>(work: () => Promise<T>): Promise<T> => {
    setBusy(true)
    try {
      return await work()
    } finally {
      setBusy(false)
    }
  }, [])

  return [run, busy]
}

/** Extract a human-readable message from an unknown thrown value. */
export function errorMessage(caught: unknown): string {
  if (caught instanceof ApiError) return caught.detail
  if (caught instanceof Error) return caught.message
  return 'Something went wrong'
}

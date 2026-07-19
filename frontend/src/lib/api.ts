/**
 * Typed fetch wrapper for the HRIS API.
 *
 * In development VITE_API_BASE is empty, so requests go to `/api/...` on the vite dev
 * server and are proxied to the backend — one origin, no CORS preflight. For a built
 * preview against a remote backend, set VITE_API_BASE to that origin.
 */

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? ''
const TOKEN_KEY = 'src_hris_token'

/** An error carrying the HTTP status and the server's `detail` message. */
export class ApiError extends Error {
  readonly status: number
  readonly detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }

  /** True when the server rejected the action because of a state conflict. */
  get isConflict(): boolean {
    return this.status === 409
  }

  /** True when the caller's role does not permit the action. */
  get isForbidden(): boolean {
    return this.status === 403
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY)
}

/** Registered by the auth provider so a 401 can bounce the user to the login screen. */
let onUnauthorised: (() => void) | null = null

export function setUnauthorisedHandler(handler: (() => void) | null): void {
  onUnauthorised = handler
}

type Query = Record<string, string | number | boolean | null | undefined>

/** Append defined query parameters to a path, skipping nulls and empty strings. */
export function withQuery(path: string, query?: Query): string {
  if (!query) return path
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === null || value === undefined || value === '') continue
    params.append(key, String(value))
  }
  const qs = params.toString()
  return qs ? `${path}?${qs}` : path
}

async function toApiError(response: Response): Promise<ApiError> {
  let detail = `${response.status} ${response.statusText}`
  try {
    const body = await response.json()
    if (typeof body?.detail === 'string') {
      detail = body.detail
    } else if (Array.isArray(body?.detail)) {
      // FastAPI validation errors arrive as a list of {loc, msg}. Surface them readably
      // rather than showing the user a raw JSON blob.
      detail = body.detail
        .map((item: { loc?: unknown[]; msg?: string }) => {
          const field = Array.isArray(item.loc) ? item.loc.slice(1).join('.') : ''
          return field ? `${field}: ${item.msg}` : item.msg
        })
        .filter(Boolean)
        .join('; ')
    }
  } catch {
    // Body was not JSON — keep the status line as the message.
  }
  return new ApiError(response.status, detail)
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken()
  const headers = new Headers(init.headers)
  if (!headers.has('Content-Type') && init.body && typeof init.body === 'string') {
    headers.set('Content-Type', 'application/json')
  }
  if (token) headers.set('Authorization', `Bearer ${token}`)

  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers })
  } catch {
    // A network-level failure is the single most confusing error for a user, so name it.
    throw new ApiError(0, 'Cannot reach the HRIS server. Check that the backend is running.')
  }

  if (response.status === 401) {
    clearToken()
    onUnauthorised?.()
    throw await toApiError(response)
  }
  if (!response.ok) throw await toApiError(response)
  if (response.status === 204) return undefined as T

  const contentType = response.headers.get('Content-Type') ?? ''
  if (!contentType.includes('application/json')) return (await response.text()) as unknown as T
  return (await response.json()) as T
}

export const api = {
  get: <T>(path: string, query?: Query) => request<T>(withQuery(path, query)),

  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) }),

  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'PATCH', body: body === undefined ? undefined : JSON.stringify(body) }),

  put: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'PUT', body: body === undefined ? undefined : JSON.stringify(body) }),

  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),

  /** Log in with the OAuth2 password form the backend expects. */
  async login(email: string, password: string): Promise<LoginResponse> {
    const form = new URLSearchParams({ username: email, password })
    const response = await fetch(`${API_BASE}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: form,
    }).catch(() => {
      throw new ApiError(0, 'Cannot reach the HRIS server. Check that the backend is running.')
    })
    if (!response.ok) throw await toApiError(response)
    return (await response.json()) as LoginResponse
  },

  /** Download a generated file (GIRO, IR8A, XLSX export) and trigger a browser save. */
  async download(path: string, fallbackName: string, query?: Query): Promise<void> {
    const token = getToken()
    const headers = new Headers()
    if (token) headers.set('Authorization', `Bearer ${token}`)

    const response = await fetch(`${API_BASE}${withQuery(path, query)}`, { headers }).catch(() => {
      throw new ApiError(0, 'Cannot reach the HRIS server. Check that the backend is running.')
    })
    if (!response.ok) throw await toApiError(response)

    const disposition = response.headers.get('Content-Disposition') ?? ''
    const match = /filename="?([^"]+)"?/.exec(disposition)
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = match?.[1] ?? fallbackName
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
  },

  /** Download a file from a POST endpoint (e.g. ad-hoc report export). */
  async downloadPost(path: string, fallbackName: string, body: unknown, query?: Query): Promise<void> {
    const token = getToken()
    const headers = new Headers()
    headers.set('Content-Type', 'application/json')
    if (token) headers.set('Authorization', `Bearer ${token}`)

    const response = await fetch(`${API_BASE}${withQuery(path, query)}`, {
      method: 'POST',
      headers,
      body: JSON.stringify(body),
    }).catch(() => {
      throw new ApiError(0, 'Cannot reach the HRIS server. Check that the backend is running.')
    })
    if (!response.ok) throw await toApiError(response)

    const disposition = response.headers.get('Content-Disposition') ?? ''
    const match = /filename="?([^"]+)"?/.exec(disposition)
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = match?.[1] ?? fallbackName
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
  },
}

export interface LoginResponse {
  access_token: string
  token_type: string
  role: string
  email: string
  employee_id: number | null
  full_name: string | null
}

export interface CurrentUser {
  id: number
  email: string
  role: string
  employee_id: number | null
  full_name: string | null
  job_title: string | null
  department_name: string | null
  is_active: boolean
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  size: number
}

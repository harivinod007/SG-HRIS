/**
 * Authentication context and role helpers.
 *
 * IMPORTANT: every role check in this file is UX only — it decides what to *show*.
 * The security boundary is the backend role guard on each endpoint. Hiding a nav item
 * never prevents access; the API refusing the request does. See docs/CONTRACT.md §3.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'

import { api, clearToken, getToken, setToken, setUnauthorisedHandler } from './api'
import type { CurrentUser } from './api'

export type Role =
  | 'ADMIN'
  | 'HR_MANAGER'
  | 'HR_EXEC'
  | 'PAYROLL_OFFICER'
  | 'MANAGER'
  | 'EMPLOYEE'

/** Roles that constitute "HR_EXEC and above" throughout the contract. */
export const HR_ROLES: Role[] = ['ADMIN', 'HR_MANAGER', 'HR_EXEC']

/** Roles permitted to see salary figures and unmasked identifiers. */
export const SENSITIVE_ROLES: Role[] = ['ADMIN', 'HR_MANAGER', 'PAYROLL_OFFICER']

/** Roles permitted to operate payroll. */
export const PAYROLL_ROLES: Role[] = ['ADMIN', 'HR_MANAGER', 'PAYROLL_OFFICER']

interface AuthState {
  user: CurrentUser | null
  loading: boolean
  login: (email: string, password: string) => Promise<void>
  logout: () => void
  hasRole: (...roles: Role[]) => boolean
  canSeeSensitive: boolean
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null)
  const [loading, setLoading] = useState(true)

  const logout = useCallback(() => {
    clearToken()
    setUser(null)
  }, [])

  // A 401 from any request means the token is gone or expired — drop the session so the
  // route guard bounces to /login instead of the page rendering half-empty.
  useEffect(() => {
    setUnauthorisedHandler(() => setUser(null))
    return () => setUnauthorisedHandler(null)
  }, [])

  useEffect(() => {
    let cancelled = false

    async function restore() {
      if (!getToken()) {
        setLoading(false)
        return
      }
      try {
        const me = await api.get<CurrentUser>('/api/auth/me')
        if (!cancelled) setUser(me)
      } catch {
        // An invalid or expired stored token is an expected state, not an error worth
        // surfacing — clear it and show the login screen.
        clearToken()
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    void restore()
    return () => {
      cancelled = true
    }
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const response = await api.login(email, password)
    setToken(response.access_token)
    const me = await api.get<CurrentUser>('/api/auth/me')
    setUser(me)
  }, [])

  const hasRole = useCallback(
    (...roles: Role[]) => (user ? roles.includes(user.role as Role) : false),
    [user],
  )

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading,
      login,
      logout,
      hasRole,
      canSeeSensitive: user ? SENSITIVE_ROLES.includes(user.role as Role) : false,
    }),
    [user, loading, login, logout, hasRole],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside an AuthProvider')
  return context
}

/** Gate a route on authentication, and optionally on a role list. */
export function RequireRole({
  roles,
  children,
}: {
  roles?: Role[]
  children: ReactNode
}) {
  const { user, loading } = useAuth()
  const location = useLocation()

  if (loading) {
    return (
      <div className="flex h-full min-h-[60vh] items-center justify-center">
        <div className="h-6 w-6 animate-spin rounded-full border-2 border-stone-300 border-t-brand-500" />
      </div>
    )
  }

  if (!user) return <Navigate to="/login" state={{ from: location.pathname }} replace />

  if (roles && !roles.includes(user.role as Role)) {
    return (
      <div className="mx-auto max-w-md py-24 text-center">
        <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-full bg-brand-50 text-brand-600">
          <svg viewBox="0 0 24 24" fill="none" className="h-5 w-5" aria-hidden="true">
            <path
              d="M12 9v4m0 4h.01M10.3 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.7 3.86a2 2 0 0 0-3.42 0Z"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </div>
        <h1 className="text-title text-stone-900">Restricted area</h1>
        <p className="mt-2 text-meta text-stone-500">
          Your role does not have access to this section. If you believe this is a mistake,
          contact your HR administrator.
        </p>
      </div>
    )
  }

  return <>{children}</>
}

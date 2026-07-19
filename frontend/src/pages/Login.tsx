import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'

import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { errorMessage } from '@/lib/useApi'
import { useToast } from '@/components/Toast'

interface DemoCredential {
  role: string
  email: string
  description: string
}

interface DemoInfoResponse {
  demo_mode: boolean
  password: string | null
  credentials: DemoCredential[]
}

/** The public sign-in page. Renders outside the Layout shell. */
export default function Login() {
  const { user, loading, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const toast = useToast()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [demoInfo, setDemoInfo] = useState<DemoInfoResponse | null>(null)

  useEffect(() => {
    let cancelled = false
    api
      .get<DemoInfoResponse>('/api/auth/demo-info')
      .then((info) => {
        if (!cancelled) setDemoInfo(info)
      })
      .catch(() => {
        // Demo hints are optional decoration — a failed fetch just means no hints show.
      })
    return () => {
      cancelled = true
    }
  }, [])

  if (!loading && user) {
    const redirectTo = (location.state as { from?: string } | null)?.from ?? '/'
    return <Navigate to={redirectTo} replace />
  }

  function fillDemo(credential: DemoCredential) {
    setEmail(credential.email)
    if (demoInfo?.password) setPassword(demoInfo.password)
    setFormError(null)
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    setSubmitting(true)
    try {
      await login(email, password)
      navigate('/')
    } catch (caught) {
      const message = errorMessage(caught)
      setFormError(message)
      toast.error(message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-canvas md:flex-row">
      {/* Brand panel */}
      <div className="flex flex-col justify-between bg-stone-900 px-8 py-10 text-white md:w-1/2 md:px-14 md:py-14 lg:w-3/5">
        <div className="flex items-center gap-3">
          <img src="/src-logo.svg" alt="" className="h-10 w-10" aria-hidden="true" />
          <span className="text-heading font-semibold tracking-wide text-white">
            Singapore Red Cross Society
          </span>
        </div>

        <div className="max-w-md py-10 md:py-0">
          <h1 className="text-display text-white">Human Resource Information System</h1>
          <p className="mt-4 text-body text-stone-300">
            One workspace for the Society's people operations — employee records, leave and
            claims, payroll, performance, recruitment and training — built around the same
            humanitarian standards the Society applies everywhere else it works.
          </p>
        </div>

        <p className="text-micro text-stone-400">
          © {new Date().getFullYear()} Singapore Red Cross Society. Internal use only.
        </p>
      </div>

      {/* Sign-in form */}
      <div className="flex flex-1 items-center justify-center px-6 py-12 sm:px-10">
        <div className="w-full max-w-sm">
          <div className="mb-8 md:hidden">
            <div className="flex items-center gap-2.5">
              <img src="/src-logo.svg" alt="" className="h-8 w-8" aria-hidden="true" />
              <span className="text-heading font-semibold text-stone-900">SRC HRIS</span>
            </div>
          </div>

          <h2 className="text-title text-stone-900">Sign in</h2>
          <p className="mt-1 text-meta text-stone-500">
            Enter your work email and password to continue.
          </p>

          <form className="mt-6 space-y-4" onSubmit={onSubmit} noValidate>
            <div>
              <label htmlFor="login-email" className="mb-1 block text-meta font-semibold text-stone-700">
                Email
              </label>
              <input
                id="login-email"
                type="email"
                autoComplete="username"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                aria-invalid={formError ? true : undefined}
                className={`input ${formError ? 'border-red-400 focus:border-red-500 focus:ring-red-500/25' : ''}`}
                placeholder="you@redcross.sg"
              />
            </div>

            <div>
              <label htmlFor="login-password" className="mb-1 block text-meta font-semibold text-stone-700">
                Password
              </label>
              <input
                id="login-password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                aria-invalid={formError ? true : undefined}
                className={`input ${formError ? 'border-red-400 focus:border-red-500 focus:ring-red-500/25' : ''}`}
                placeholder="••••••••"
              />
            </div>

            {formError && (
              <p role="alert" className="text-meta text-red-600">
                {formError}
              </p>
            )}

            <button type="submit" disabled={submitting} className="btn-primary w-full justify-center">
              {submitting ? 'Signing in…' : 'Sign in'}
            </button>
          </form>

          {demoInfo?.demo_mode && demoInfo.credentials.length > 0 && (
            <div className="mt-8 border-t border-stone-200 pt-6">
              <p className="label-micro">Demo accounts</p>
              <p className="mt-1 text-meta text-stone-500">
                This is a demonstration deployment. Pick a role to fill the form.
              </p>
              <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {demoInfo.credentials.map((credential) => (
                  <button
                    key={credential.email}
                    type="button"
                    onClick={() => fillDemo(credential)}
                    className="card p-3 text-left transition-colors hover:border-brand-300 hover:bg-brand-50/40"
                  >
                    <span className="block text-meta font-semibold text-stone-800">
                      {credential.role}
                    </span>
                    <span className="mt-0.5 block truncate text-micro text-stone-500">
                      {credential.email}
                    </span>
                    <span className="mt-0.5 block text-micro text-stone-400">
                      {credential.description}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

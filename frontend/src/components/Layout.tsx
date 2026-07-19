import { useEffect, useRef, useState } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'

import { useAuth } from '@/lib/auth'
import { useFetch } from '@/lib/useApi'
import { formatDate, humaniseRole, initials } from '@/lib/format'
import { Sidebar } from './Sidebar'

interface NotificationRow {
  id: number
  title: string
  message: string
  severity: string
  due_date: string | null
  is_read: boolean
}

/** The application shell: fixed sidebar, topbar with user menu and notification bell. */
export function Layout() {
  const { user, logout, hasRole } = useAuth()
  const location = useLocation()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [bellOpen, setBellOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)
  const bellRef = useRef<HTMLDivElement>(null)

  // The notification inbox is an HR-scoped endpoint. Fetching it for every role would
  // guarantee a 403 for employees on every page load, so the bell is only wired up for
  // roles the backend will actually serve.
  const canSeeAlerts = hasRole('ADMIN', 'HR_MANAGER', 'HR_EXEC')
  const { data: notificationPage } = useFetch<{ items: NotificationRow[] } | NotificationRow[]>(
    canSeeAlerts ? '/api/workflow/notifications?is_read=false&size=8' : null,
    [location.pathname, canSeeAlerts],
  )
  const notifications = Array.isArray(notificationPage)
    ? notificationPage
    : (notificationPage?.items ?? [])
  const unread = notifications.length

  // Close the mobile drawer on navigation, so a tap-through never leaves it hanging open.
  useEffect(() => {
    setDrawerOpen(false)
    setMenuOpen(false)
    setBellOpen(false)
  }, [location.pathname])

  useEffect(() => {
    function onClickAway(event: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) setMenuOpen(false)
      if (bellRef.current && !bellRef.current.contains(event.target as Node)) setBellOpen(false)
    }
    document.addEventListener('mousedown', onClickAway)
    return () => document.removeEventListener('mousedown', onClickAway)
  }, [])

  return (
    <div className="flex min-h-screen bg-canvas">
      {/* Desktop sidebar */}
      <div className="hidden lg:block">
        <div className="fixed inset-y-0 left-0">
          <Sidebar />
        </div>
      </div>

      {/* Mobile drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div
            className="absolute inset-0 bg-stone-900/50"
            onClick={() => setDrawerOpen(false)}
            aria-hidden="true"
          />
          <div className="absolute inset-y-0 left-0 animate-fade-in">
            <Sidebar onNavigate={() => setDrawerOpen(false)} />
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-30 border-b border-stone-200 bg-surface/90 backdrop-blur">
          <div className="flex items-center gap-3 px-4 py-2.5 sm:px-6">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open navigation"
              className="btn-ghost -ml-1 px-2 lg:hidden"
            >
              <svg viewBox="0 0 24 24" fill="none" className="h-5 w-5" aria-hidden="true">
                <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
              </svg>
            </button>

            <Link to="/" className="flex items-center gap-2 lg:hidden">
              <img src="/src-logo.svg" alt="" className="h-7 w-7 rounded" aria-hidden="true" />
              <span className="text-meta font-bold text-stone-900">SRC HRIS</span>
            </Link>

            <div className="flex-1" />

            {/* Notifications */}
            <div className={`relative ${canSeeAlerts ? '' : 'hidden'}`} ref={bellRef}>
              <button
                type="button"
                onClick={() => setBellOpen((open) => !open)}
                aria-label={`Notifications${unread ? `, ${unread} unread` : ''}`}
                className="btn-ghost relative px-2"
              >
                <svg viewBox="0 0 24 24" fill="none" className="h-5 w-5" aria-hidden="true">
                  <path
                    d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0"
                    stroke="currentColor"
                    strokeWidth="1.6"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
                {unread > 0 && (
                  <span className="tabular absolute right-0.5 top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-brand-500 px-1 text-[10px] font-bold text-white">
                    {unread > 9 ? '9+' : unread}
                  </span>
                )}
              </button>

              {bellOpen && (
                <div className="animate-fade-in absolute right-0 mt-1.5 w-80 overflow-hidden rounded-card border border-stone-200 bg-surface shadow-raised">
                  <div className="border-b border-stone-200 px-3.5 py-2.5">
                    <p className="text-heading text-stone-900">Notifications</p>
                  </div>
                  <div className="max-h-80 overflow-y-auto">
                    {unread === 0 ? (
                      <p className="px-3.5 py-6 text-center text-meta text-stone-500">
                        Nothing needs your attention.
                      </p>
                    ) : (
                      <ul className="divide-y divide-stone-100">
                        {notifications.slice(0, 8).map((item) => (
                          <li key={item.id} className="px-3.5 py-2.5">
                            <p className="text-meta font-semibold text-stone-800">{item.title}</p>
                            <p className="mt-0.5 text-meta text-stone-500">{item.message}</p>
                            {item.due_date && (
                              <p className="mt-1 text-micro uppercase text-stone-400">
                                Due {formatDate(item.due_date)}
                              </p>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <Link
                    to="/workflow/alerts"
                    className="block border-t border-stone-200 bg-stone-50/60 px-3.5 py-2 text-center text-meta font-semibold text-brand-700 hover:bg-stone-100"
                  >
                    View all alerts
                  </Link>
                </div>
              )}
            </div>

            {/* User menu */}
            <div className="relative" ref={menuRef}>
              <button
                type="button"
                onClick={() => setMenuOpen((open) => !open)}
                aria-label="Account menu"
                aria-expanded={menuOpen}
                className="flex items-center gap-2 rounded-lg px-1.5 py-1 transition-colors hover:bg-stone-100"
              >
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-brand-500 text-micro font-bold text-white">
                  {initials(user?.full_name ?? user?.email)}
                </span>
                <span className="hidden min-w-0 text-left sm:block">
                  <span className="block truncate text-meta font-semibold text-stone-800">
                    {user?.full_name ?? user?.email}
                  </span>
                  <span className="block text-micro uppercase text-stone-500">
                    {humaniseRole(user?.role)}
                  </span>
                </span>
              </button>

              {menuOpen && (
                <div className="animate-fade-in absolute right-0 mt-1.5 w-56 overflow-hidden rounded-card border border-stone-200 bg-surface shadow-raised">
                  <div className="border-b border-stone-200 px-3.5 py-2.5">
                    <p className="truncate text-meta font-semibold text-stone-800">
                      {user?.full_name ?? '—'}
                    </p>
                    <p className="truncate text-meta text-stone-500">{user?.email}</p>
                    {user?.job_title && (
                      <p className="mt-0.5 truncate text-micro uppercase text-stone-400">
                        {user.job_title}
                        {user.department_name ? ` · ${user.department_name}` : ''}
                      </p>
                    )}
                  </div>
                  <Link
                    to="/self-service"
                    className="block px-3.5 py-2 text-meta text-stone-700 hover:bg-stone-50"
                  >
                    My workspace
                  </Link>
                  <Link
                    to="/my-payslips"
                    className="block px-3.5 py-2 text-meta text-stone-700 hover:bg-stone-50"
                  >
                    My payslips
                  </Link>
                  <button
                    type="button"
                    onClick={logout}
                    className="w-full border-t border-stone-200 px-3.5 py-2 text-left text-meta font-semibold text-brand-700 hover:bg-brand-50"
                  >
                    Sign out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-content flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <Outlet />
        </main>

        <footer className="border-t border-stone-200 px-4 py-3 sm:px-6 lg:px-8">
          <p className="text-micro text-stone-400">
            Singapore Red Cross Society HRIS — demonstration system. CPF, IRAS and GIRO
            values are configuration and must be verified before production payroll.
          </p>
        </footer>
      </div>
    </div>
  )
}

import { NavLink } from 'react-router-dom'

import { useAuth } from '@/lib/auth'
import type { Role } from '@/lib/auth'

interface NavItem {
  to: string
  label: string
  roles?: Role[]
  end?: boolean
}

interface NavGroup {
  title: string
  items: NavItem[]
}

const ALL: Role[] = ['ADMIN', 'HR_MANAGER', 'HR_EXEC', 'PAYROLL_OFFICER', 'MANAGER', 'EMPLOYEE']
const HR_PLUS: Role[] = ['ADMIN', 'HR_MANAGER', 'HR_EXEC']
const PAYROLL: Role[] = ['ADMIN', 'HR_MANAGER', 'PAYROLL_OFFICER']
const MGMT: Role[] = ['ADMIN', 'HR_MANAGER', 'HR_EXEC', 'MANAGER']

/**
 * The navigation model.
 *
 * `roles` here only decides what is SHOWN. The backend guard is the security boundary —
 * hiding a link does not protect the endpoint behind it. See docs/CONTRACT.md §3.
 */
export const NAV_GROUPS: NavGroup[] = [
  {
    title: 'Overview',
    items: [
      { to: '/', label: 'Dashboard', roles: ALL, end: true },
      { to: '/self-service', label: 'My workspace', roles: ALL },
      { to: '/my-payslips', label: 'My payslips', roles: ALL },
    ],
  },
  {
    title: 'People',
    items: [
      { to: '/employees', label: 'Employees', roles: HR_PLUS },
      { to: '/org-chart', label: 'Org chart', roles: ALL },
    ],
  },
  {
    title: 'Payroll',
    items: [
      { to: '/payroll/runs', label: 'Payroll runs', roles: PAYROLL },
      { to: '/payroll/groups', label: 'Payroll groups', roles: PAYROLL },
      { to: '/payroll/statutory-filings', label: 'Statutory filings', roles: PAYROLL },
    ],
  },
  {
    title: 'Leave & claims',
    items: [
      { to: '/leave/requests', label: 'Leave requests', roles: ALL },
      { to: '/leave/balances', label: 'Leave balances', roles: ALL },
      { to: '/claims', label: 'Claims', roles: ALL },
      { to: '/benefits', label: 'Benefits', roles: ALL },
    ],
  },
  {
    title: 'Time',
    items: [
      { to: '/attendance', label: 'Attendance', roles: ALL },
      { to: '/attendance/roster', label: 'Roster', roles: MGMT },
    ],
  },
  {
    title: 'Performance',
    items: [
      { to: '/performance/cycles', label: 'Review cycles', roles: HR_PLUS },
      { to: '/performance/history', label: 'Review history', roles: ALL },
      { to: '/performance/ranking', label: 'Department ranking', roles: MGMT },
    ],
  },
  {
    title: 'Lifecycle',
    items: [
      { to: '/lifecycle/onboarding', label: 'Onboarding', roles: MGMT },
      { to: '/lifecycle/offboarding', label: 'Offboarding', roles: MGMT },
      { to: '/assets', label: 'Assets', roles: HR_PLUS },
    ],
  },
  {
    title: 'Recruitment',
    items: [
      { to: '/recruitment/requisitions', label: 'Requisitions', roles: MGMT },
      { to: '/recruitment/vacancies', label: 'Vacancies', roles: HR_PLUS },
      { to: '/recruitment/candidates', label: 'Candidates', roles: HR_PLUS },
      { to: '/recruitment/interviews', label: 'Interviews', roles: MGMT },
      { to: '/recruitment/offers', label: 'Offers', roles: ['ADMIN', 'HR_MANAGER'] },
    ],
  },
  {
    title: 'Learning',
    items: [
      { to: '/training/courses', label: 'Course catalogue', roles: ALL },
      { to: '/training/certifications', label: 'Certifications', roles: HR_PLUS },
    ],
  },
  {
    title: 'Analytics',
    items: [
      { to: '/reports', label: 'Reports', roles: HR_PLUS },
      { to: '/reports/builder', label: 'Report builder', roles: HR_PLUS },
      { to: '/workflow/alerts', label: 'Workflow & alerts', roles: [...HR_PLUS] },
    ],
  },
  {
    title: 'Administration',
    items: [
      { to: '/admin/users', label: 'Users & roles', roles: ['ADMIN'] },
      { to: '/admin/audit-log', label: 'Audit log', roles: ['ADMIN'] },
      { to: '/admin/statutory-settings', label: 'Statutory settings', roles: PAYROLL },
      { to: '/service-centre', label: 'Service centre', roles: ALL },
    ],
  },
]

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { user } = useAuth()
  const role = user?.role as Role | undefined

  const groups = NAV_GROUPS.map((group) => ({
    ...group,
    items: group.items.filter((item) => !item.roles || (role && item.roles.includes(role))),
  })).filter((group) => group.items.length > 0)

  return (
    <nav
      aria-label="Main navigation"
      className="flex h-full w-64 shrink-0 flex-col border-r border-stone-800 bg-stone-900"
    >
      <div className="flex items-center gap-2.5 border-b border-stone-800 px-4 py-4">
        <img src="/src-logo.svg" alt="" aria-hidden="true" className="h-8 w-8 rounded-md" />
        <div className="min-w-0">
          <p className="truncate text-meta font-bold tracking-tight text-white">
            Singapore Red Cross
          </p>
          <p className="text-micro font-semibold uppercase text-stone-500">HRIS</p>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-2.5 py-3">
        {groups.map((group) => (
          <div key={group.title} className="mb-4">
            <p className="px-2.5 pb-1.5 text-micro font-semibold uppercase text-stone-500">
              {group.title}
            </p>
            <ul className="space-y-0.5">
              {group.items.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      `relative flex items-center rounded-md px-2.5 py-1.5 text-meta transition-colors ${
                        isActive
                          ? 'bg-stone-800 font-semibold text-white'
                          : 'text-stone-400 hover:bg-stone-800/60 hover:text-stone-100'
                      }`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive && (
                          <span
                            aria-hidden="true"
                            className="absolute left-0 top-1/2 h-4 w-0.5 -translate-y-1/2 rounded-full bg-brand-500"
                          />
                        )}
                        {item.label}
                      </>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      <div className="border-t border-stone-800 px-4 py-3">
        <p className="text-micro text-stone-600">
          Demonstration system. Statutory values require review before production use.
        </p>
      </div>
    </nav>
  )
}

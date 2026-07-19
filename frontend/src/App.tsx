import { Route, Routes } from 'react-router-dom'

import { Layout } from './components/Layout'
import { RequireRole } from './lib/auth'
import type { Role } from './lib/auth'

// --- Page imports -----------------------------------------------------------------
// SINGLE WRITER (docs/CONTRACT.md §10). All 38 inventory pages plus the NotFound
// catch-all are registered here up front, so no navigation link is ever dead.
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import Employees from './pages/Employees'
import EmployeeDetail from './pages/EmployeeDetail'
import OrgChart from './pages/OrgChart'
import SelfService from './pages/SelfService'
import MyPayslips from './pages/MyPayslips'
import PayrollRuns from './pages/PayrollRuns'
import PayrollRunDetail from './pages/PayrollRunDetail'
import StatutoryFilings from './pages/StatutoryFilings'
import PayrollGroups from './pages/PayrollGroups'
import LeaveRequests from './pages/LeaveRequests'
import LeaveBalances from './pages/LeaveBalances'
import Claims from './pages/Claims'
import Benefits from './pages/Benefits'
import PerformanceCycles from './pages/PerformanceCycles'
import PerformanceReview from './pages/PerformanceReview'
import DepartmentRanking from './pages/DepartmentRanking'
import PerformanceHistory from './pages/PerformanceHistory'
import Onboarding from './pages/Onboarding'
import Offboarding from './pages/Offboarding'
import Assets from './pages/Assets'
import Requisitions from './pages/Requisitions'
import Vacancies from './pages/Vacancies'
import Candidates from './pages/Candidates'
import Interviews from './pages/Interviews'
import Offers from './pages/Offers'
import TrainingCourses from './pages/TrainingCourses'
import Certifications from './pages/Certifications'
import Roster from './pages/Roster'
import Attendance from './pages/Attendance'
import Reports from './pages/Reports'
import ReportBuilder from './pages/ReportBuilder'
import WorkflowAlerts from './pages/WorkflowAlerts'
import AdminUsersRoles from './pages/AdminUsersRoles'
import AuditLog from './pages/AuditLog'
import ServiceCentre from './pages/ServiceCentre'
import StatutorySettings from './pages/StatutorySettings'
import NotFound from './pages/NotFound'

const HR_PLUS: Role[] = ['ADMIN', 'HR_MANAGER', 'HR_EXEC']
const PAYROLL: Role[] = ['ADMIN', 'HR_MANAGER', 'PAYROLL_OFFICER']
const MGMT: Role[] = ['ADMIN', 'HR_MANAGER', 'HR_EXEC', 'MANAGER']
const ADMIN: Role[] = ['ADMIN']

/** Wrap an element in the auth/role gate. */
function guard(element: React.ReactNode, roles?: Role[]) {
  return <RequireRole roles={roles}>{element}</RequireRole>
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />

      <Route element={guard(<Layout />)}>
        {/* Overview */}
        <Route index element={<Dashboard />} />
        <Route path="self-service" element={<SelfService />} />
        <Route path="my-payslips" element={<MyPayslips />} />

        {/* People */}
        <Route path="employees" element={guard(<Employees />, HR_PLUS)} />
        <Route path="employees/:id" element={<EmployeeDetail />} />
        <Route path="org-chart" element={<OrgChart />} />

        {/* Payroll */}
        <Route path="payroll/runs" element={guard(<PayrollRuns />, PAYROLL)} />
        <Route path="payroll/runs/:id" element={guard(<PayrollRunDetail />, PAYROLL)} />
        <Route
          path="payroll/statutory-filings"
          element={guard(<StatutoryFilings />, PAYROLL)}
        />
        <Route path="payroll/groups" element={guard(<PayrollGroups />, PAYROLL)} />

        {/* Leave, claims and benefits */}
        <Route path="leave/requests" element={<LeaveRequests />} />
        <Route path="leave/balances" element={<LeaveBalances />} />
        <Route path="claims" element={<Claims />} />
        <Route path="benefits" element={<Benefits />} />

        {/* Performance */}
        <Route path="performance/cycles" element={guard(<PerformanceCycles />, HR_PLUS)} />
        <Route path="performance/reviews/:id" element={<PerformanceReview />} />
        <Route path="performance/ranking" element={guard(<DepartmentRanking />, MGMT)} />
        <Route path="performance/history" element={<PerformanceHistory />} />

        {/* Lifecycle */}
        <Route path="lifecycle/onboarding" element={guard(<Onboarding />, MGMT)} />
        <Route path="lifecycle/offboarding" element={guard(<Offboarding />, MGMT)} />
        <Route path="assets" element={guard(<Assets />, HR_PLUS)} />

        {/* Recruitment */}
        <Route path="recruitment/requisitions" element={guard(<Requisitions />, MGMT)} />
        <Route path="recruitment/vacancies" element={guard(<Vacancies />, HR_PLUS)} />
        <Route path="recruitment/candidates" element={guard(<Candidates />, HR_PLUS)} />
        <Route path="recruitment/interviews" element={guard(<Interviews />, MGMT)} />
        <Route
          path="recruitment/offers"
          element={guard(<Offers />, ['ADMIN', 'HR_MANAGER'])}
        />

        {/* Learning */}
        <Route path="training/courses" element={<TrainingCourses />} />
        <Route path="training/certifications" element={guard(<Certifications />, HR_PLUS)} />

        {/* Time and attendance */}
        <Route path="attendance" element={<Attendance />} />
        <Route path="attendance/roster" element={guard(<Roster />, MGMT)} />

        {/* Analytics */}
        <Route path="reports" element={guard(<Reports />, HR_PLUS)} />
        <Route path="reports/builder" element={guard(<ReportBuilder />, HR_PLUS)} />
        <Route path="workflow/alerts" element={guard(<WorkflowAlerts />, HR_PLUS)} />

        {/* Administration and governance */}
        <Route path="admin/users" element={guard(<AdminUsersRoles />, ADMIN)} />
        <Route path="admin/audit-log" element={guard(<AuditLog />, ADMIN)} />
        <Route
          path="admin/statutory-settings"
          element={guard(<StatutorySettings />, PAYROLL)}
        />
        <Route path="service-centre" element={<ServiceCentre />} />

        {/* Catch-all — an unmatched URL is never a blank screen. */}
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}

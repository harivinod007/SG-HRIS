/**
 * Generate placeholder page modules so App.tsx compiles before the page batches land.
 *
 * Every stub carries the marker TODO_UNBUILT_PAGE. The pre-review self-audit greps for
 * that marker and FAILS if any survives, so an unbuilt page can never ship silently.
 * Existing files are never overwritten — a real page always wins.
 */

import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const pagesDir = join(here, '..', 'src', 'pages')

const PAGES = [
  'Login', 'Dashboard', 'Employees', 'EmployeeDetail', 'OrgChart', 'SelfService',
  'MyPayslips', 'PayrollRuns', 'PayrollRunDetail', 'StatutoryFilings', 'PayrollGroups',
  'LeaveRequests', 'LeaveBalances', 'Claims', 'Benefits', 'PerformanceCycles',
  'PerformanceReview', 'DepartmentRanking', 'PerformanceHistory', 'Onboarding',
  'Offboarding', 'Assets', 'Requisitions', 'Vacancies', 'Candidates', 'Interviews',
  'Offers', 'TrainingCourses', 'Certifications', 'Roster', 'Attendance', 'Reports',
  'ReportBuilder', 'WorkflowAlerts', 'AdminUsersRoles', 'AuditLog', 'ServiceCentre',
  'StatutorySettings',
]

mkdirSync(pagesDir, { recursive: true })

let created = 0
let skipped = 0

for (const name of PAGES) {
  const path = join(pagesDir, `${name}.tsx`)
  if (existsSync(path)) {
    skipped += 1
    continue
  }
  const source = `import { PageHeader } from '@/components/PageHeader'

// TODO_UNBUILT_PAGE — this placeholder must be replaced with the real page.
export default function ${name}() {
  return (
    <>
      <PageHeader title="${name}" />
      <div className="card p-6 text-meta text-stone-500">Not yet built.</div>
    </>
  )
}
`
  writeFileSync(path, source, 'utf8')
  created += 1
}

console.log(`STUBS_CREATED=${created}`)
console.log(`STUBS_SKIPPED=${skipped}`)
console.log(`TOTAL_PAGES=${PAGES.length}`)

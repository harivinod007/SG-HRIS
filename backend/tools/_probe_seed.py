"""Throwaway probe: why does employee 13 have no payslips? Deleted after use."""

import sqlite3

conn = sqlite3.connect("hris.db")
q = conn.execute

cols = [r[1] for r in q("PRAGMA table_info(employees)")]
print("EMPLOYEE COLUMNS:", cols)

print("EMPLOYEE 13:")
for row in q("select id, staff_no, first_name, payroll_group_id, status, employment_type from employees where id = 13"):
    print("  ", row)

print("GROUP DISTRIBUTION:")
for row in q(
    "select payroll_group_id, count(*), sum(case when status='ACTIVE' then 1 else 0 end) "
    "from employees group by payroll_group_id"
):
    print("  group_id, total, active:", row)

print("GROUPS COVERED BY RUNS:")
for row in q("select id, payroll_group_id, period_start from payroll_runs"):
    print("  run:", row)

print("EMPLOYEES WITHOUT PAYSLIPS:")
for row in q(
    "select e.id, e.first_name, e.payroll_group_id, e.status from employees e "
    "where e.id not in (select distinct employee_id from payslips) order by e.id"
):
    print("  ", row)

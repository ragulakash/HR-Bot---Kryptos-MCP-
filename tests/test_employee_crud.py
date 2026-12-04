from datetime import date
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.employee_service import (
    create_employee,
    delete_employee,
    get_all_employees,
    get_employee_by_code,
    update_employee,
)
from utils.database import SessionLocal

db = SessionLocal()

try:
    print("\n--- CREATE EMPLOYEE ---")
    employee = create_employee(
        db=db,
        employee_code="EMP002",
        first_name="Priya",
        last_name="Sharma",
        email="priya@kryptos.com",
        department_name="HR",
        joining_date=date(2026, 2, 10)
    )
    print("Created:", employee.first_name, employee.last_name)

    print("\n--- READ EMPLOYEE ---")
    employee = get_employee_by_code(db, "EMP002")
    if employee:
        print("Name:", employee.first_name, employee.last_name)
        print("Email:", employee.email)
        print("Department:", employee.department.name)

    print("\n--- READ ALL EMPLOYEES ---")
    employees = get_all_employees(db)
    print("Total employees in database:", len(employees))

    print("\n--- UPDATE EMPLOYEE ---")
    updated_employee = update_employee(
        db=db,
        employee_code="EMP002",
        first_name="Priyanka"
    )
    if updated_employee:
        print("Updated name:", updated_employee.first_name)

    print("\n--- DELETE EMPLOYEE ---")
    deleted = delete_employee(db, "EMP002")
    print("Deleted successfully:", deleted)

finally:
    db.close()

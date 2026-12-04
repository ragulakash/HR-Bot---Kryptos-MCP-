from datetime import date
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.employee_service import create_employee
from utils.database import SessionLocal

db = SessionLocal()

try:
    employee = create_employee(
        db=db,
        employee_code="EMP001",
        first_name="Arun",
        last_name="Kumar",
        email="arun@kryptos.com",
        department_name="IT",
        joining_date=date(2026, 1, 15)
    )

    print("Employee created successfully!")
    print("Employee ID:", employee.id)
    print("Employee Name:", employee.first_name, employee.last_name)
    print("Email:", employee.email)
    print("Department:", employee.department.name)

finally:
    db.close()

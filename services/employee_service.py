from datetime import date
from sqlalchemy.orm import Session

from models.employee import Department, Employee


def create_department(db: Session, department_name: str):
    department = db.query(Department).filter(
        Department.name == department_name
    ).first()

    if department:
        return department

    department = Department(name=department_name)
    db.add(department)
    db.commit()
    db.refresh(department)
    return department


def create_employee(
    db: Session,
    employee_code: str,
    first_name: str,
    last_name: str,
    email: str,
    department_name: str,
    joining_date: date
):
    existing_employee = db.query(Employee).filter(
        Employee.employee_code == employee_code
    ).first()
    if existing_employee:
        raise ValueError("Employee code already exists")

    existing_email = db.query(Employee).filter(
        Employee.email == email
    ).first()
    if existing_email:
        raise ValueError("Employee email already exists")

    department = create_department(db, department_name)

    employee = Employee(
        employee_code=employee_code,
        first_name=first_name,
        last_name=last_name,
        email=email,
        department_id=department.id,
        date_of_joining=joining_date
    )

    db.add(employee)
    db.commit()
    db.refresh(employee)
    return employee


def get_employee_by_code(db: Session, employee_code: str):
    return db.query(Employee).filter(
        Employee.employee_code == employee_code
    ).first()


def get_all_employees(db: Session):
    return db.query(Employee).all()


def update_employee(
    db: Session,
    employee_code: str,
    first_name: str = None,
    last_name: str = None,
    email: str = None,
    department_name: str = None
):
    employee = get_employee_by_code(db, employee_code)
    if not employee:
        return None

    if first_name is not None:
        employee.first_name = first_name

    if last_name is not None:
        employee.last_name = last_name

    if email is not None:
        existing_email = db.query(Employee).filter(
            Employee.email == email,
            Employee.id != employee.id
        ).first()
        if existing_email:
            raise ValueError("Email already belongs to another employee")
        employee.email = email

    if department_name is not None:
        department = create_department(db, department_name)
        employee.department_id = department.id

    db.commit()
    db.refresh(employee)
    return employee


def delete_employee(db: Session, employee_code: str):
    employee = get_employee_by_code(db, employee_code)
    if not employee:
        return False

    db.delete(employee)
    db.commit()
    return True


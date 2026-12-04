from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from models.schemas import (
    EmployeeCreate,
    EmployeeResponse,
    EmployeeUpdate,
)
from services.employee_service import (
    create_employee,
    delete_employee,
    get_all_employees,
    get_employee_by_code,
    update_employee,
)
from utils.database import get_db

router = APIRouter(
    prefix="/employees",
    tags=["Employees"]
)


@router.post("/", response_model=EmployeeResponse, status_code=201)
def create_new_employee(
    employee_data: EmployeeCreate,
    db: Session = Depends(get_db)
):
    try:
        employee = create_employee(
            db=db,
            employee_code=employee_data.employee_code,
            first_name=employee_data.first_name,
            last_name=employee_data.last_name,
            email=str(employee_data.email),
            department_name=employee_data.department_name,
            joining_date=employee_data.joining_date
        )
        return employee
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error))


@router.get("/", response_model=list[EmployeeResponse])
def read_all_employees(
    db: Session = Depends(get_db)
):
    return get_all_employees(db)


@router.get("/{employee_code}", response_model=EmployeeResponse)
def read_employee(
    employee_code: str,
    db: Session = Depends(get_db)
):
    employee = get_employee_by_code(db, employee_code)
    if not employee:
        raise HTTPException(
            status_code=404,
            detail="Employee not found"
        )
    return employee


@router.put("/{employee_code}", response_model=EmployeeResponse)
def update_existing_employee(
    employee_code: str,
    employee_data: EmployeeUpdate,
    db: Session = Depends(get_db)
):
    try:
        employee = update_employee(
            db=db,
            employee_code=employee_code,
            first_name=employee_data.first_name,
            last_name=employee_data.last_name,
            email=str(employee_data.email) if employee_data.email else None,
            department_name=employee_data.department_name
        )
        if not employee:
            raise HTTPException(
                status_code=404,
                detail="Employee not found"
            )
        return employee
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error))


@router.delete("/{employee_code}", status_code=204)
def remove_employee(
    employee_code: str,
    db: Session = Depends(get_db)
):
    deleted = delete_employee(db, employee_code)
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Employee not found"
        )
    return None


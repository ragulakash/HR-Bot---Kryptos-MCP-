from datetime import date
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ----------------------------------------
# Chat Schemas
# ----------------------------------------

class ChatMessage(BaseModel):
    role: str = Field(..., description="Role of the sender: 'user' or 'assistant'")
    content: str = Field(..., description="Text content of the message")


class ChatQueryRequest(BaseModel):
    message: str = Field(..., description="The employee's HR question or request", min_length=1)
    conversation_history: Optional[List[ChatMessage]] = Field(
        default=None,
        description="Prior conversation turns for context"
    )
    conversation_id: Optional[str] = Field(
        default=None,
        description="Optional conversation thread ID"
    )


class ChatQueryResponse(BaseModel):
    answer: str = Field(..., description="The assistant's generated response")
    tool_calls_made: List[Dict[str, Any]] = Field(
        default=[],
        description="List of tools invoked during query processing"
    )
    elapsed_seconds: float = Field(..., description="Total processing time in seconds")
    conversation_id: Optional[str] = Field(default=None, description="Active conversation thread ID")


# Legacy alias compatibility
ChatRequest = ChatQueryRequest
ChatResponse = ChatQueryResponse


# ----------------------------------------
# Employee Schemas
# ----------------------------------------

class EmployeeCreate(BaseModel):
    employee_code: str
    first_name: str
    last_name: str
    email: EmailStr
    department_name: str
    joining_date: date


class EmployeeUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[EmailStr] = None
    department_name: Optional[str] = None


class EmployeeResponse(BaseModel):
    id: int
    employee_code: str
    first_name: str
    last_name: str
    email: str
    department_id: int
    date_of_joining: date
    employment_status: str

    model_config = ConfigDict(from_attributes=True)


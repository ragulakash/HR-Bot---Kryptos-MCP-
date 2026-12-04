import logging
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from models.schemas import ChatQueryRequest, ChatQueryResponse
from services.ai_assistant import HRAssistantService
from utils.auth_helper import extract_auth_token, http_bearer_security

logger = logging.getLogger("chat-controller")
router = APIRouter(prefix="/chat", tags=["AI HR Assistant"])

assistant_service = HRAssistantService()


@router.post("/", response_model=ChatQueryResponse)
@router.post("/query", response_model=ChatQueryResponse)
async def query_hr_assistant(
    request: ChatQueryRequest,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(http_bearer_security),
    authorization: Optional[str] = Header(None)
):
    """
    Query the AI HR Assistant.
    Can answer:
    1. Static Company Policy Questions (via pgvector RAG)
    2. Dynamic Personal HRMS Data (leave balances, leave history, WFH, pending attendance)
    3. Today's Attendance Summaries (Role-based for HR and Reporting Managers)

    Authorization:
    Click 'Authorize' in Swagger UI and paste your JWT token (no need to type 'Bearer ').
    """
    try:
        auth_token = extract_auth_token(credentials, authorization)

        history_list = None
        if request.conversation_history:
            history_list = [msg.model_dump() for msg in request.conversation_history]

        result = await assistant_service.answer_query(
            question=request.message,
            conversation_history=history_list,
            auth_token=auth_token
        )

        return ChatQueryResponse(
            answer=result["answer"],
            tool_calls_made=result.get("tool_calls_made", []),
            elapsed_seconds=result.get("elapsed_seconds", 0.0),
            conversation_id=request.conversation_id
        )

    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error handling HR chat query: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to process HR query: {str(e)}")


import os
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from config import Config
from utils.auth_helper import (
    JWTHelper,
    extract_auth_token,
    get_default_auth_token,
    http_bearer_security,
)

router = APIRouter(tags=["System & Diagnostics"])


@router.get("/health")
async def health_check():
    """Health check for core dependencies."""
    status = Config.get_status()
    is_healthy = bool(status.get("azure_openai_configured") or status.get("gemini_api_key_present"))
    return {
        "status": "healthy" if is_healthy else "degraded",
        "service": "AI HR Assistant",
        "details": status
    }


@router.get("/config-check")
async def config_check():
    """Detailed configuration telemetry check."""
    status = Config.get_status()
    return JSONResponse(status)


@router.get("/api/status")
async def api_status():
    """Returns AI Assistant capabilities and active service status."""
    return {
        "message": "Welcome to AI HR Assistant",
        "status": "Running",
        "capabilities": [
            "Static HR Policy Q&A (Document RAG)",
            "Dynamic Leave Balances & History (HRMS Portal)",
            "Work From Home (WFH) Records",
            "Attendance & Regularization Tracking",
            "Today's Leave & WFH Daily Summaries (HR & Reporting Manager RBAC)",
            "Employee Management"
        ]
    }


@router.get("/api/role-scope")
async def get_caller_role_scope(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(http_bearer_security),
    authorization: Optional[str] = Header(None)
):
    """Dynamically returns the caller's role, permissions, and attendance visibility scope."""
    token = extract_auth_token(credentials, authorization) or get_default_auth_token()
    return JWTHelper.resolve_caller_scope(token)



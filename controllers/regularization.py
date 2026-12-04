"""Controller for Automated Regularization Agent and Manager Actions."""

import logging
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from services.agents.regularization_agent import auto_regularization_agent
from utils.auth_helper import extract_auth_token, http_bearer_security

logger = logging.getLogger("regularization-controller")
router = APIRouter(prefix="/regularization", tags=["Regularization Agent"])


class SingleRegularizationActionRequest(BaseModel):
    regularization_id: int = Field(..., description="The ID of the regularization request to approve or reject")
    approve: bool = Field(True, description="True to approve, False to reject")
    comments: Optional[str] = Field(None, description="Optional manager review notes")


class BatchAutoApproveRequest(BaseModel):
    comments: Optional[str] = Field(None, description="Optional bulk approval note")


@router.get("/agent/audit")
async def get_regularization_audit(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(http_bearer_security),
    authorization: Optional[str] = Header(None),
):
    """Fetch live audit of pending regularizations cross-referenced against MyIntervals timesheets.
    
    Identifies records qualifying for zero-supervision autonomous approval vs
    those requiring manager review.
    """
    try:
        auth_token = extract_auth_token(credentials, authorization)
        res = await auto_regularization_agent.evaluate_pending_regularizations(auth_token=auth_token)
        return res
    except Exception as e:
        logger.error(f"Error generating regularization audit: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to generate audit: {str(e)}")


@router.post("/agent/action")
async def process_single_regularization(
    payload: SingleRegularizationActionRequest,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(http_bearer_security),
    authorization: Optional[str] = Header(None),
):
    """Approve or reject a single regularization request."""
    try:
        auth_token = extract_auth_token(credentials, authorization)
        res = await auto_regularization_agent.execute_single_decision(
            regularization_id=payload.regularization_id,
            approve=payload.approve,
            comments=payload.comments,
        )
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("message", "Action failed"))
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error processing regularization #{payload.regularization_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/agent/auto-approve")
async def auto_approve_unsupervised_regularizations(
    payload: Optional[BatchAutoApproveRequest] = None,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(http_bearer_security),
    authorization: Optional[str] = Header(None),
):
    """Automatically approve all pending regularizations meeting the zero-supervision criteria."""
    try:
        auth_token = extract_auth_token(credentials, authorization)
        comments = payload.comments if payload else None
        res = await auto_regularization_agent.execute_auto_approval_unsupervised(
            auth_token=auth_token,
            comments=comments,
        )
        return res
    except Exception as e:
        logger.error(f"Error during bulk auto-approval: {e}")
        raise HTTPException(status_code=500, detail=str(e))

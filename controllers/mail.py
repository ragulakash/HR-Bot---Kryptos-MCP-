import os
from typing import Optional
from fastapi import APIRouter, Depends, Header, Query, Response
from pydantic import BaseModel

from services.mail_service import MailReportService
from utils.auth_helper import extract_auth_token

router = APIRouter(prefix="/api/mail", tags=["Mail Automation & Weekly Reports"])


class SendReportRequest(BaseModel):
    recipient_email: str
    week_input: Optional[str] = "previous week"


@router.get("/config-status")
async def get_mail_config_status():
    """Check if SMTP credentials are configured in the environment."""
    smtp_host = os.getenv("SMTP_HOST")
    smtp_user = os.getenv("SMTP_USER")
    smtp_pass = os.getenv("SMTP_PASS")
    return {
        "configured": bool(smtp_host and smtp_user and smtp_pass),
        "smtp_host": smtp_host or "Not configured",
        "sender": os.getenv("SMTP_FROM") or smtp_user or "Default",
    }


@router.get("/preview-weekly-report")
async def preview_weekly_report(
    week_input: str = Query("previous week", description="Week reference, e.g. 'previous week', 'this week', '16-11-2026'"),
    authorization: Optional[str] = Header(None)
):
    """Render the exact professional HTML email report in the browser for instant visual preview."""
    token = extract_auth_token(authorization=authorization)
    data = await MailReportService.generate_weekly_report_data(week_input=week_input, auth_token=token)
    html_content = MailReportService.build_html_email(data)
    return Response(content=html_content, media_type="text/html")


@router.post("/send-weekly-report")
async def send_weekly_report(
    payload: SendReportRequest,
    authorization: Optional[str] = Header(None)
):
    """Trigger on-demand email delivery of the weekly timesheet deficit and project updates report."""
    token = extract_auth_token(authorization=authorization)
    res = await MailReportService.send_weekly_report(
        recipient_email=payload.recipient_email,
        week_input=payload.week_input or "previous week",
        auth_token=token
    )
    return res

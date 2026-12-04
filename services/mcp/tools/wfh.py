import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx

from services.mcp.auth import JWTHelper, get_current_auth_token
from services.mcp.document_utils import normalize_document_input
from services.mcp.instance import api_client, mcp

logger = logging.getLogger("hrms-mcp-server")


@mcp.tool()
async def get_wfh_history(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    page_number: int = 1,
    page_size: int = 12,
) -> Dict[str, Any]:
    """
    Get WFH history for the current employee.
    """
    current_token = get_current_auth_token()
    emp_id = JWTHelper.get_emp_id_from_token(current_token) if current_token else None

    if not emp_id:
        return {
            "success": False,
            "error": "Could not extract employee ID from authentication token",
            "message": "Authentication error: Could not extract employee ID from token",
        }

    # Default to current month range if not provided
    if not from_date or not to_date:
        today = datetime.now()
        month_start = today.replace(day=1).strftime("%Y-%m-%d")
        next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        month_end = (next_month - timedelta(days=1)).strftime("%Y-%m-%d")
        from_date = from_date or month_start
        to_date = to_date or month_end

    payload = {
        "empId": emp_id,
        "pageNumber": page_number,
        "pageSize": page_size,
        "fromDate": from_date,
        "toDate": to_date,
    }

    result = await api_client.get_wfh_history(payload)
    if isinstance(result, dict) and "success" not in result:
        result["success"] = "error" not in result
    return result


@mcp.tool()
async def get_my_wfh_history(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None
) -> str:
    """Fetch past and pending Work From Home (WFH) requests for the employee as formatted summary text."""
    raw = await get_wfh_history(from_date=from_date, to_date=to_date)
    data = raw.get("data", {}) if isinstance(raw, dict) else {}
    items = data.get("items", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    if not items:
        return f"No WFH records found between {from_date} and {to_date}."

    status_names = {0: "Pending", 1: "Approved", 2: "Rejected", 3: "Cancelled"}
    period_str = f"({from_date} to {to_date})" if from_date and to_date else ""
    lines = [
        f"### 🏠 Work From Home (WFH) History {period_str} (Total: {len(items)} record(s))",
        ""
    ]
    for idx, item in enumerate(items, 1):
        f_date = item.get("fromDate", "N/A")
        t_date = item.get("toDate", "N/A")
        days = item.get("numberOfDays", item.get("noOfDays", "N/A"))
        st = item.get("status")
        st_str = status_names.get(st, str(st) if st is not None else "Unknown")
        reason = item.get("reason") or item.get("remarks") or "No reason provided"
        lines.append(f"{idx}. **WFH Window:** `{f_date}` to `{t_date}` (`{days} day(s)`) | Status: `{st_str}`")
        lines.append(f"   - **Reason:** *\"{reason}\"*")
        lines.append("")
    return "\n".join(lines).strip()


@mcp.tool()
async def get_wfh_approvals(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    status: Optional[str] = None,
    page_number: int = 1,
    page_size: int = 12,
) -> Dict[str, Any]:
    """
    Get WFH requests for approval (team WFH).
    """
    current_token = get_current_auth_token()
    manager_id = JWTHelper.get_emp_id_from_token(current_token) if current_token else None

    if not manager_id:
        return {
            "success": False,
            "error": "Could not extract manager ID from authentication token",
            "message": "Authentication error: Could not extract manager ID from token",
        }

    if not from_date or not to_date:
        today = datetime.now()
        month_start = today.replace(day=1).strftime("%Y-%m-%d")
        next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        month_end = (next_month - timedelta(days=1)).strftime("%Y-%m-%d")
        from_date = from_date or month_start
        to_date = to_date or month_end

    payload = {
        "reportingManagerId": str(manager_id),
        "pageNumber": page_number,
        "pageSize": page_size,
        "fromDate": from_date,
        "toDate": to_date,
        # API requires query field even when not filtering
        "query": "",
    }
    if status is not None:
        normalized_status = status
        if isinstance(status, str):
            status_key = status.strip().lower()
            status_map = {
                "pending": 0,
                "approved": 1,
                "rejected": 2,
                "revoked": 3,
                "withdrawn": 4,
            }
            if status_key.isdigit():
                normalized_status = int(status_key)
            elif status_key in status_map:
                normalized_status = status_map[status_key]
            else:
                normalized_status = None
        if isinstance(normalized_status, int):
            payload["status"] = normalized_status

    result = await api_client.get_wfh_history(payload)
    if isinstance(result, dict) and "success" not in result:
        result["success"] = "error" not in result
    return result


@mcp.tool()
async def get_wfh_by_id(wfh_id: int) -> Dict[str, Any]:
    """
    Get WFH request by ID.
    """
    result = await api_client.get_wfh_by_id(wfh_id)
    if isinstance(result, dict) and "success" not in result:
        result["success"] = "error" not in result
    return result


@mcp.tool()
async def calculate_wfh_days(
    from_date: str,
    to_date: str,
    from_day_part: int = 3,
    to_day_part: int = 3,
) -> Dict[str, Any]:
    """
    Calculate WFH days for a given date range.
    """
    current_token = get_current_auth_token()
    emp_id = JWTHelper.get_emp_id_from_token(current_token) if current_token else None

    if not emp_id:
        return {
            "success": False,
            "error": "Could not extract employee ID from authentication token",
            "message": "Authentication error: Could not extract employee ID from token",
        }

    payload = {
        "employeeId": emp_id,
        "fromDate": from_date,
        "toDate": to_date,
        "fromDayPart": from_day_part,
        "toDayPart": to_day_part,
    }
    result = await api_client.calculate_wfh_days(payload)
    if isinstance(result, dict) and "success" not in result:
        result["success"] = "error" not in result
    return result


@mcp.tool()
async def apply_wfh(
    from_date: str,
    to_date: str,
    remarks: str,
    number_of_days: Optional[float] = None,
    from_day_part: int = 3,
    to_day_part: int = 3,
    wfh_reason: Optional[str] = None,
    is_medical: bool = False,
    emergency_contact: Optional[str] = None,
    wfh_reason_document: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Apply for WFH.
    """
    current_token = get_current_auth_token()
    emp_id = JWTHelper.get_emp_id_from_token(current_token) if current_token else None

    if not emp_id:
        return {
            "success": False,
            "error": "Could not extract employee ID from authentication token",
            "message": "Authentication error: Could not extract employee ID from token",
        }

    normalized_days = number_of_days
    if isinstance(number_of_days, float) and number_of_days.is_integer():
        normalized_days = int(number_of_days)

    if normalized_days is None:
        try:
            from_dt = datetime.strptime(from_date, "%Y-%m-%d")
            to_dt = datetime.strptime(to_date, "%Y-%m-%d")
            day_span = (to_dt - from_dt).days + 1
            normalized_days = max(day_span, 1)
            if int(from_day_part) in (1, 2):
                normalized_days -= 0.5
            if int(to_day_part) in (1, 2) and to_date != from_date:
                normalized_days -= 0.5
        except Exception:
            normalized_days = None

    payload = {
        "empId": str(emp_id),
        "fromDate": from_date,
        "toDate": to_date,
        "fromDayPart": int(from_day_part),
        "toDayPart": int(to_day_part),
        "numberOfDays": normalized_days,
        "wfhreason": wfh_reason or remarks,
        "isMedical": bool(is_medical),
        "emergencyContact": str(emergency_contact) if emergency_contact is not None else None,
        "wfhReasonDocument": wfh_reason_document,
    }

    normalized_wfh_document, document_error = normalize_document_input(
        wfh_reason_document,
        label="medical document",
        strict=bool(is_medical),
    )
    if document_error:
        return document_error
    if is_medical and not normalized_wfh_document:
        return {
            "success": False,
            "error": "Medical document is required",
            "message": "Please upload a medical document for this medical WFH request.",
        }
    payload["wfhReasonDocument"] = normalized_wfh_document

    try:
        result = await api_client.apply_wfh(payload)
        if isinstance(result, dict) and "success" not in result:
            result["success"] = "error" not in result
        return result
    except httpx.HTTPStatusError as e:
        return {
            "success": False,
            "error": f"HTTP {e.response.status_code}",
            "details": e.response.text,
        }


@mcp.tool()
async def bulk_wfh_action(
    wfh_transaction_ids: List[int],
    status: int,
) -> Dict[str, Any]:
    """
    Bulk approve (status=1) or reject (status=2) WFH requests.
    """
    result = await api_client.bulk_wfh_action(wfh_transaction_ids, status)
    if isinstance(result, dict) and "success" not in result:
        result["success"] = "error" not in result
    return result

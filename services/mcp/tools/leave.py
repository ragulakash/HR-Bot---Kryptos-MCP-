import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from services.mcp.auth import JWTHelper, get_current_auth_token
from services.mcp.document_utils import normalize_document_input
from services.mcp.instance import api_client, mcp

logger = logging.getLogger("hrms-mcp-server")


@mcp.tool()
async def get_leave_history(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    emp_id: Optional[int] = None,
    status: Optional[int] = None,
    page_number: int = 1,
    page_size: int = 10
) -> Dict[str, Any]:
    """
    Get leave history based on filters.

    Parameters:
    - from_date: Start date (YYYY-MM-DD format). Defaults to today if not provided.
    - to_date: End date (YYYY-MM-DD format). Optional.
    - emp_id: Employee ID filter. Null to get all employees.
    - status: Leave status filter. Null for all statuses.
    - page_number: Page number (default: 1)
    - page_size: Records per page (default: 10)

    Returns:
    - Paginated leave history
    """
    # If emp_id not provided, derive from JWT so this becomes "my leave history"
    if emp_id is None:
        current_token = get_current_auth_token()
        emp_id = JWTHelper.get_emp_id_from_token(current_token) if current_token else None

    # Sensible default range: current month if not provided
    if not from_date or not to_date:
        today = datetime.now()
        month_start = today.replace(day=1).strftime("%Y-%m-%d")
        # Approximate month end by adding 32 days then going back to day 1 minus 1
        next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        month_end = (next_month - timedelta(days=1)).strftime("%Y-%m-%d")
        from_date = from_date or month_start
        to_date = to_date or month_end

    # Build payload
    payload = {
        "empId": emp_id,
        "reportingManagerId": None,
        "status": status,
        "pageNumber": page_number,
        "pageSize": page_size,
        "sortOrder": None,
        "sortBy": None,
        "searchTerm": None,
        "companyId": None,
        "branchId": None,
        "fromDate": from_date,
        "toDate": to_date
    }

    logger.info(f" Getting leave history with payload: {json.dumps(payload, indent=2)}")
    return await api_client.get_leave_history(payload)


@mcp.tool()
async def get_my_leave_history(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    status: Optional[str] = None
) -> str:
    """Fetch past and pending leave requests for the employee as formatted summary text."""
    status_code = None
    if status:
        s = status.strip().lower()
        if "pend" in s:
            status_code = 0
        elif "appr" in s:
            status_code = 1
        elif "reject" in s:
            status_code = 2

    raw = await get_leave_history(from_date=from_date, to_date=to_date, status=status_code)
    data = raw.get("data", {}) if isinstance(raw, dict) else {}
    items = data.get("items", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    if not items:
        return f"No leave records found between {from_date} and {to_date}."

    status_names = {0: "Pending", 1: "Approved", 2: "Rejected", 3: "Cancelled"}
    period_str = f"({from_date} to {to_date})" if from_date and to_date else ""
    lines = [
        f"### 🌴 My Leave History {period_str} (Total: {len(items)} record(s))",
        ""
    ]
    for idx, item in enumerate(items, 1):
        l_type = item.get("leaveTypeName", item.get("leaveType", "Leave"))
        f_date = item.get("fromDate", item.get("startDate", "N/A"))
        t_date = item.get("toDate", item.get("endDate", "N/A"))
        days = item.get("numberOfDays", item.get("noOfDays", "N/A"))
        st = item.get("status")
        st_str = status_names.get(st, str(st) if st is not None else "Unknown")
        reason = item.get("reason") or "No reason provided"
        lines.append(f"{idx}. **{l_type}** ({days} day(s)) | Status: `{st_str}`")
        lines.append(f"   - **Dates:** `{f_date}` to `{t_date}`")
        lines.append(f"   - **Reason:** *\"{reason}\"*")
        lines.append("")
    return "\n".join(lines).strip()


@mcp.tool()
async def get_leave_approvals(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    status: int = 0,
    page_number: int = 1,
    page_size: int = 12,
) -> Dict[str, Any]:
    """
    Get leave requests for approval (team leave).

    Parameters:
    - from_date: Start date (YYYY-MM-DD). Defaults to current month if not provided.
    - to_date: End date (YYYY-MM-DD). Defaults to current month if not provided.
    - status: Leave status filter (default: 0 for pending)
    - page_number: Page number (default: 1)
    - page_size: Records per page (default: 12)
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
        "status": status,
    }

    logger.info(f" Getting leave approvals with payload: {json.dumps(payload, indent=2)}")
    result = await api_client.get_leave_history(payload)
    if isinstance(result, dict) and "success" not in result:
        result["success"] = "error" not in result
    return result


@mcp.tool()
async def get_leave_statuses() -> Dict[str, Any]:
    """
    Get all possible leave statuses in the system.

    Returns:
    - List of leave statuses with their IDs and names
    """
    return await api_client.get_leave_statuses()


@mcp.tool()
async def get_leave_entitlements(year: Optional[int] = None) -> Dict[str, Any]:
    """
    Get annual leave entitlements (allocations) for the current employee.

    Parameters:
    - year: Leave year (e.g., 2026). Defaults to current year if not provided.

    Returns:
    - List of entitlements for each leave type, including totalAllocated and leaveTypeName.
    """
    # Resolve employee id from the JWT token, same as apply_leave
    current_token = get_current_auth_token()
    if not current_token:
        return {
            "success": False,
            "error": "No authentication token available",
            "message": "Server configuration error: No authentication token",
            "meta": {
                "request": {
                    "method": "GET",
                    "path": "/api/LeaveEntitlements/filter",
                    "year": year,
                    "auth_token_present": False,
                }
            },
        }

    emp_id = JWTHelper.get_emp_id_from_token(current_token)
    if not emp_id:
        return {
            "success": False,
            "error": "Could not extract employee ID from authentication token",
            "message": "Authentication error: Could not extract employee ID from token",
            "meta": {
                "request": {
                    "method": "GET",
                    "path": "/api/LeaveEntitlements/filter",
                    "year": year,
                    "auth_token_present": True,
                }
            },
        }

    if year is None:
        year = datetime.now().year

    result = await api_client.get_leave_entitlements(emp_id, year)
    if isinstance(result, dict):
        result["meta"] = {
            "request": {
                "method": "GET",
                "path": "/api/LeaveEntitlements/filter",
                "query": {
                    "empId": emp_id,
                    "year": year,
                },
                "auth_token_present": bool(current_token),
                "token_uid": emp_id,
            }
        }
    # Ensure a consistent success flag
    if isinstance(result, dict) and "success" not in result:
        result["success"] = "error" not in result
    return result


@mcp.tool()
async def calculate_leave_days(
    leave_type_id: int,
    from_date: str,
    to_date: str,
    from_leave_day_part: int = 3,
    to_leave_day_part: int = 3,
) -> Dict[str, Any]:
    """
    Calculate total leave days, calendar days, and exceeding days for a given range.

    Parameters:
    - leave_type_id: ID of the leave type (REQUIRED)
    - from_date: Start date (YYYY-MM-DD) (REQUIRED)
    - to_date: End date (YYYY-MM-DD) (REQUIRED)
    - from_leave_day_part: Day part for start (1=First Half, 2=Second Half, 3=Full Day, default: 3)
    - to_leave_day_part: Day part for end (1=First Half, 2=Second Half, 3=Full Day, default: 3)

    Returns (from API):
    - totalLeaveDays: Effective leave days to be applied
    - totalCalendarDays: Number of calendar days in the range
    - exceedingDays: Days beyond current balance (if any)
    - isExceedingBalance: Whether this range exceeds available balance
    """
    # Match mobile app payload: include employeeId from JWT
    current_token = get_current_auth_token()
    emp_id = JWTHelper.get_emp_id_from_token(current_token) if current_token else None

    payload = {
        "leaveTypeId": leave_type_id,
        "fromDate": from_date,
        "toDate": to_date,
        "fromLeaveDayPart": from_leave_day_part,
        "toLeaveDayPart": to_leave_day_part,
        "employeeId": emp_id,
    }
    return await api_client.calculate_leave_days(payload)


@mcp.tool()
async def get_leave_policies() -> Dict[str, Any]:
    """
    Get all leave policies configured in the HRMS.

    Typically used for additional validation or explaining policy-based restrictions.
    """
    return await api_client.get_leave_policies()


@mcp.tool()
async def get_leave_types() -> Dict[str, Any]:
    """
    Get all available leave types from the HRMS API.

    Returns:
    - List of leave types with their IDs, names, and properties
    - Each leave type includes: leaveTypeId, leaveTypeName, shortCode, isPaidLeave, isActive
    """
    try:
        result = await api_client.get_leave_types()

        # Check if result is a dict with an error
        if isinstance(result, dict) and result.get("error"):
            logger.warning(f"get_leave_types API failed: {result.get('error')}")
            logger.info("Returning empty fallback leave types (IDs must never be guessed)")
            return {
                "fallback": True,
                "message": "Could not fetch leave types from API.",
                "leave_types": [],
                "original_error": result.get("error")
            }

        # If result is a list (successful API call), return it properly formatted
        if isinstance(result, list):
            return {
                "success": True,
                "leave_types": result,
                "message": f"Found {len(result)} active leave types"
            }

        # If result is a dict without error, return it
        return result

    except Exception as e:
        logger.error(f"Exception in get_leave_types tool: {e}")
        return {
            "fallback": True,
            "message": "Error fetching leave types. No fallback IDs are provided; IDs must come from the HRMS API only.",
            "leave_types": [],
            "error": str(e)
        }


@mcp.tool()
async def get_leave_day_parts() -> Dict[str, Any]:
    """
    Get all possible leave day parts.

    Returns:
    - List of day parts:
      1: First Half
      2: Second Half
      3: Full Day
    """
    return await api_client.get_leave_day_parts()


@mcp.tool()
async def apply_leave(
    leave_type_id: int,
    from_date: str,
    to_date: str,
    leave_reason: str,
    from_leave_day_part: int = 3,
    to_leave_day_part: int = 3,
    number_of_days: Optional[float] = None,
    remarks: Optional[str] = None,
    is_medical_leave: bool = False,
    leave_document: Optional[str] = None,
    emergency_contact: Optional[str] = None
) -> Dict[str, Any]:
    """
    Apply for leave. Employee ID is automatically extracted from the JWT token.

    IMPORTANT: empId is extracted from the 'uid' field in your JWT token.

    Parameters:
    - leave_type_id: ID of the leave type (REQUIRED)
    - from_date: Start date (YYYY-MM-DD) (REQUIRED)
    - to_date: End date (YYYY-MM-DD) (REQUIRED)
    - leave_reason: Reason for leave (REQUIRED - cannot be empty)
    - from_leave_day_part: Day part for start (1=First Half, 2=Second Half, 3=Full Day, default: 3)
    - to_leave_day_part: Day part for end (1=First Half, 2=Second Half, 3=Full Day, default: 3)
    - number_of_days: Number of days (auto-calculated if not provided)
    - remarks: Additional remarks (optional)
    - is_medical_leave: Whether medical leave (default: False)
    - leave_document: File name, URL, raw base64 string, or base64 data URI (optional)
    - emergency_contact: Emergency contact number (optional)

    Returns:
    - Success status and leave application details
    """

    logger.info("="*80)
    logger.info(" APPLY LEAVE TOOL CALLED")
    logger.info(f"Parameters received:")
    logger.info(f"  - leave_type_id: {leave_type_id}")
    logger.info(f"  - from_date: {from_date}")
    logger.info(f"  - to_date: {to_date}")
    logger.info(f"  - leave_reason: {leave_reason}")
    logger.info(f"  - from_leave_day_part: {from_leave_day_part}")
    logger.info(f"  - to_leave_day_part: {to_leave_day_part}")
    logger.info("="*80)

    # Get FRESH auth token
    current_token = get_current_auth_token()

    if not current_token:
        logger.error(" No AUTH_TOKEN available in environment")
        return {
            "success": False,
            "error": "No authentication token available",
            "message": "Server configuration error: No authentication token"
        }

    logger.info(f" Current token length: {len(current_token)}")

    # Extract empId from JWT token
    emp_id = JWTHelper.get_emp_id_from_token(current_token)

    if not emp_id:
        logger.error(" Failed to extract empId from token")
        return {
            "success": False,
            "error": "Could not extract employee ID from authentication token",
            "message": "Authentication error: Could not extract employee ID from token"
        }

    logger.info(f" Successfully extracted empId={emp_id} from JWT token")

    # Validate required fields
    if not leave_reason or leave_reason.strip() == "":
        logger.error(" Leave reason is empty")
        return {
            "success": False,
            "error": "Leave reason is required and cannot be empty",
            "message": "Validation error: Leave reason is required"
        }

    # Calculate number of days if not provided
    if number_of_days is None:
        try:
            start = datetime.strptime(from_date, "%Y-%m-%d")
            end = datetime.strptime(to_date, "%Y-%m-%d")
            days_diff = (end - start).days + 1

            # Adjust for half days
            if from_leave_day_part != 3:
                days_diff -= 0.5
            if to_leave_day_part != 3 and from_date != to_date:
                days_diff -= 0.5

            number_of_days = max(0.5, days_diff)
            logger.info(f" Calculated number_of_days: {number_of_days}")
        except ValueError as e:
            logger.error(f" Date parsing error: {e}")
            return {
                "success": False,
                "error": f"Invalid date format: {str(e)}",
                "message": "Validation error: Invalid date format. Use YYYY-MM-DD"
            }

    # Validate number_of_days
    if number_of_days < 0.5 or number_of_days > 365:
        logger.error(f" Invalid number_of_days: {number_of_days}")
        return {
            "success": False,
            "error": f"Number of days must be between 0.5 and 365. Got: {number_of_days}",
            "message": f"Validation error: Invalid number of days ({number_of_days})"
        }

    normalized_leave_document, document_error = normalize_document_input(
        leave_document,
        label="medical document",
        strict=bool(is_medical_leave),
    )
    if document_error:
        return document_error
    if is_medical_leave and not normalized_leave_document:
        return {
            "success": False,
            "error": "Medical document is required",
            "message": "Please upload a medical document for this medical leave request.",
        }

    # Build leave application payload
    leave_data = {
        "empId": emp_id,
        "leaveTypeId": leave_type_id,
        "fromDate": from_date,
        "fromLeaveDayPart": from_leave_day_part,
        "toDate": to_date,
        "toLeaveDayPart": to_leave_day_part,
        "numberOfDays": number_of_days,
        "leaveReason": leave_reason,
        "remarks": remarks,
        "isMedicalLeave": is_medical_leave,
        "leaveDocument": normalized_leave_document,
        "emergencyContact": emergency_contact
    }

    logger.info(f"Sending leave application for empId={emp_id}")
    logger.info(f"Full Payload: {json.dumps(leave_data, indent=2)}")

    result = await api_client.apply_leave(leave_data)

    if result.get("success"):
        logger.info(f" Leave application successful for empId={emp_id}")
    else:
        logger.error(f" Leave application failed for empId={emp_id}: {result.get('error')}")

    return result


@mcp.tool()
async def bulk_leave_action(
    leave_transaction_ids: List[int],
    status: int,
) -> Dict[str, Any]:
    """
    Bulk approve (status=1) or reject (status=2) leave requests.
    """
    result = await api_client.bulk_leave_action(leave_transaction_ids, status)
    if isinstance(result, dict) and "success" not in result:
        result["success"] = "error" not in result
    return result


@mcp.tool()
async def get_my_leave_balances(year: Optional[int] = None) -> str:
    """Fetch remaining leave balances for the authenticated employee."""
    logger.info(f"MCP Tool executed: get_my_leave_balances(year={year})")
    raw = await get_leave_entitlements(year=year)
    if not raw.get("success"):
        return f"Unable to fetch leave entitlements: {raw.get('error', 'Unknown error')}"

    entitlements = raw.get("entitlements", [])
    if not entitlements:
        return f"No leave entitlement records found for {year or datetime.now().year}."

    target_year = year or datetime.now().year
    lines = [
        f"### 🌴 Employee Leave Balances ({target_year})",
        "",
        "| Leave Type | Total Allocated | Used to Date | Available Balance | Status |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]

    def _to_num(val):
        if val is None:
            return None
        try:
            f = float(val)
            return int(f) if f.is_integer() else f
        except (ValueError, TypeError):
            return None

    for item in entitlements:
        name = item.get("leaveTypeName", "Unknown Leave Type")
        leave_id = item.get("leaveTypeId", "N/A")
        allocated = _to_num(item.get("totalAllocated")) or 0
        used = _to_num(item.get("totalUsed")) or 0

        bal = None
        for key in ["balance", "availableBalance", "remainingBalance", "remaining"]:
            v = _to_num(item.get(key))
            if v is not None:
                bal = v
                break

        if bal is None:
            bal = max(0, allocated - used)

        status_badge = "🟢 Available" if bal > 0 else "⚪ Exhausted"
        lines.append(f"| **{name}** | `{allocated} days` | `{used} days` | **`{bal} days`** | {status_badge} |")

    lines.append("")
    lines.append("*Leave entitlements are synchronized live with Kryptos HRMS portal policies.*")
    return "\n".join(lines)


@mcp.tool()
async def calculate_proposed_leave(
    leave_type_id: int,
    from_date: str,
    to_date: str
) -> str:
    """Calculate effective working days and Loss of Pay (LOP) for a proposed leave window."""
    current_token = get_current_auth_token()
    emp_id = JWTHelper.get_emp_id_from_token(current_token) if current_token else None
    payload = {
        "empId": emp_id,
        "leaveTypeId": leave_type_id,
        "fromDate": from_date,
        "toDate": to_date,
        "fromLeaveDayPart": 1,
        "toLeaveDayPart": 1,
    }
    calc = await api_client.calculate_leave_days(payload)
    if "error" in calc:
        return f"Unable to calculate leave days: {calc.get('error', 'Calculation failed')}"

    total_days = calc.get("totalLeaveDays", calc.get("noOfDays", "N/A"))
    exceeding = calc.get("exceedingDays", 0)
    is_exceeding = calc.get("isExceedingBalance", False)

    msg = f"Leave Calculation ({from_date} to {to_date}):\n- Effective Leave Days: {total_days}"
    if is_exceeding or (isinstance(exceeding, (int, float)) and exceeding > 0):
        msg += f"\n- Warning: This request exceeds your balance by {exceeding} day(s) (Loss Of Pay)."
    else:
        msg += "\n- This request is within your available balance."
    return msg


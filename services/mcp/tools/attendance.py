import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from services.mcp.auth import JWTHelper, get_current_auth_token
from services.mcp.instance import api_client, mcp
from utils.auth_helper import JWTHelper as GlobalJWTHelper

logger = logging.getLogger("hrms-mcp-attendance")


def _format_leave_items(items: List[Dict[str, Any]]) -> str:
    if not items:
        return "*(No employees on leave recorded for today)*"
    status_map = {0: "Pending Approval", 1: "Approved", 2: "Rejected", 3: "Cancelled"}
    lines = []
    for idx, it in enumerate(items, 1):
        name = it.get("employeeName") or it.get("empName") or it.get("name") or "Employee"
        code = it.get("employeeCode") or it.get("empCode") or "N/A"
        dept = it.get("departmentName") or it.get("department") or "N/A"
        l_type = it.get("leaveTypeName") or it.get("leaveType") or "Leave"
        session = it.get("session") or it.get("dayPart") or it.get("duration") or "Full Day"
        st_raw = it.get("status")
        st_text = it.get("statusName") or status_map.get(st_raw, str(st_raw) if st_raw is not None else "Unknown")
        reason = it.get("reason") or "No reason specified"
        lines.append(f"{idx}. **{name}** (`{code}`) — *{dept}*")
        lines.append(f"   - **Leave Type:** {l_type} ({session}) | Status: `{st_text}`")
        lines.append(f"   - **Reason:** *\"{reason}\"*")
    return "\n".join(lines)


def _format_wfh_items(items: List[Dict[str, Any]]) -> str:
    if not items:
        return "*(No employees working from home recorded for today)*"
    status_map = {0: "Pending Approval", 1: "Approved", 2: "Rejected", 3: "Cancelled"}
    lines = []
    for idx, it in enumerate(items, 1):
        name = it.get("employeeName") or it.get("empName") or it.get("name") or it.get("userName") or "Employee"
        code = it.get("employeeCode") or it.get("empCode") or "N/A"
        dept = it.get("departmentName") or it.get("department") or "N/A"
        reason = it.get("reason") or it.get("wfhReason") or it.get("remarks") or it.get("comments") or "Special WFH"
        st_raw = it.get("status")
        st_text = it.get("statusName") or status_map.get(st_raw, str(st_raw) if st_raw is not None else "Approved")
        wfh_type = it.get("wfhType") or it.get("type") or "Work From Home"
        lines.append(f"{idx}. **{name}** (`{code}`) — *{dept}*")
        lines.append(f"   - **WFH Type:** {wfh_type} | Status: `{st_text}`")
        lines.append(f"   - **Reason:** *\"{reason}\"*")
    return "\n".join(lines)

@mcp.tool()
async def get_todays_leave_update(date: Optional[str] = None, auth_token: Optional[str] = None) -> str:
    """Fetch today's leave update for HR (organization-wide) or Reporting Manager (team reportees)."""
    token = auth_token or get_current_auth_token()
    scope_info = GlobalJWTHelper.resolve_caller_scope(token)
    scope = scope_info.get("scope")

    if scope == "UNAUTHORIZED":
        return (
            "Access Denied: You do not have permission to view team or organization attendance updates. "
            "This summary is strictly restricted to Reporting Managers and HR personnel."
        )

    manager_id = scope_info.get("emp_id") if scope == "TEAM" else None
    target_date = date or datetime.now().strftime("%Y-%m-%d")

    res = await api_client.get_todays_leave_records(
        scope=scope,
        manager_id=manager_id,
        target_date=target_date,
        auth_token=token
    )

    if not res.get("success"):
        return f"Unable to fetch today's leave records: {res.get('error', 'Unknown portal error')}"

    data = res.get("data", {})
    raw_items = data.get("items") or data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    if not isinstance(raw_items, list):
        raw_items = []

    items = []
    for it in raw_items:
        f_date = str(it.get("fromDate") or it.get("startDate") or "")[:10]
        t_date = str(it.get("toDate") or it.get("endDate") or "")[:10]
        if f_date and t_date:
            if f_date <= target_date <= t_date:
                items.append(it)
        elif f_date:
            if f_date == target_date:
                items.append(it)
        else:
            items.append(it)

    role_label = "Organization-Wide (HR View)" if scope == "ORGANIZATION" else f"Team View (Manager: {scope_info.get('user_name', 'Manager')})"
    formatted = _format_leave_items(items)
    pending_count = sum(1 for it in items if it.get("status") == 0 or "pending" in str(it.get("statusName", "")).lower())

    return (
        f"### 🏖️ Today's Leave Update (`{target_date}`)\n\n"
        f"> 🛡️ **Access Scope:** `{role_label}`  \n"
        f"> 📊 **Summary Metrics:** `{len(items)}` on leave today · `{pending_count}` pending approval\n\n"
        f"#### Employees on Leave:\n"
        f"{formatted}"
    )


@mcp.tool()
async def get_todays_wfh_update(date: Optional[str] = None, auth_token: Optional[str] = None) -> str:
    """Fetch today's WFH update for HR (organization-wide) or Reporting Manager (team reportees)."""
    token = auth_token or get_current_auth_token()
    scope_info = GlobalJWTHelper.resolve_caller_scope(token)
    scope = scope_info.get("scope")

    if scope == "UNAUTHORIZED":
        return (
            "Access Denied: You do not have permission to view team or organization attendance updates. "
            "This summary is strictly restricted to Reporting Managers and HR personnel."
        )

    manager_id = scope_info.get("emp_id") if scope == "TEAM" else None
    target_date = date or datetime.now().strftime("%Y-%m-%d")

    res = await api_client.get_todays_wfh_records(
        scope=scope,
        manager_id=manager_id,
        target_date=target_date,
        auth_token=token
    )

    if not res.get("success"):
        return f"Unable to fetch today's WFH records: {res.get('error', 'Unknown portal error')}"

    data = res.get("data", {})
    raw_items = data.get("items") or data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    if not isinstance(raw_items, list):
        raw_items = []

    items = []
    for it in raw_items:
        f_date = str(it.get("fromDate") or it.get("startDate") or "")[:10]
        t_date = str(it.get("toDate") or it.get("endDate") or "")[:10]
        if f_date and t_date:
            if f_date <= target_date <= t_date:
                items.append(it)
        elif f_date:
            if f_date == target_date:
                items.append(it)
        else:
            items.append(it)

    role_label = "Organization-Wide (HR View)" if scope == "ORGANIZATION" else f"Team View (Manager: {scope_info.get('user_name', 'Manager')})"
    formatted = _format_wfh_items(items)

    return (
        f"### 🏠 Today's Work From Home (WFH) Update (`{target_date}`)\n\n"
        f"> 🛡️ **Access Scope:** `{role_label}`  \n"
        f"> 📊 **Summary Metrics:** `{len(items)}` employee(s) working from home today\n\n"
        f"#### Employees on WFH:\n"
        f"{formatted}"
    )


@mcp.tool()
async def get_todays_attendance_overview(date: Optional[str] = None, auth_token: Optional[str] = None) -> str:
    """Fetch comprehensive daily summary combining both Leaves and WFH for HR or Reporting Manager."""
    token = auth_token or get_current_auth_token()
    scope_info = GlobalJWTHelper.resolve_caller_scope(token)
    scope = scope_info.get("scope")

    if scope == "UNAUTHORIZED":
        return (
            "Access Denied: You do not have permission to view team or organization attendance updates. "
            "This summary is strictly restricted to Reporting Managers and HR personnel."
        )

    manager_id = scope_info.get("emp_id") if scope == "TEAM" else None
    target_date = date or datetime.now().strftime("%Y-%m-%d")

    leave_res = await api_client.get_todays_leave_records(
        scope=scope,
        manager_id=manager_id,
        target_date=target_date,
        auth_token=token
    )
    wfh_res = await api_client.get_todays_wfh_records(
        scope=scope,
        manager_id=manager_id,
        target_date=target_date,
        auth_token=token
    )

    leave_data = leave_res.get("data", {}) if leave_res.get("success") else {}
    raw_leaves = leave_data.get("items") or leave_data.get("data") if isinstance(leave_data, dict) else (leave_data if isinstance(leave_data, list) else [])
    if not isinstance(raw_leaves, list):
        raw_leaves = []

    leave_items = []
    for it in raw_leaves:
        f_date = str(it.get("fromDate") or it.get("startDate") or "")[:10]
        t_date = str(it.get("toDate") or it.get("endDate") or "")[:10]
        if f_date and t_date:
            if f_date <= target_date <= t_date:
                leave_items.append(it)
        elif f_date:
            if f_date == target_date:
                leave_items.append(it)
        else:
            leave_items.append(it)

    wfh_data = wfh_res.get("data", {}) if wfh_res.get("success") else {}
    raw_wfh = wfh_data.get("items") or wfh_data.get("data") if isinstance(wfh_data, dict) else (wfh_data if isinstance(wfh_data, list) else [])
    if not isinstance(raw_wfh, list):
        raw_wfh = []

    wfh_items = []
    for it in raw_wfh:
        f_date = str(it.get("fromDate") or it.get("startDate") or "")[:10]
        t_date = str(it.get("toDate") or it.get("endDate") or "")[:10]
        if f_date and t_date:
            if f_date <= target_date <= t_date:
                wfh_items.append(it)
        elif f_date:
            if f_date == target_date:
                wfh_items.append(it)
        else:
            wfh_items.append(it)

    role_label = "Organization-Wide (HR View)" if scope == "ORGANIZATION" else f"Team View (Manager: {scope_info.get('user_name', 'Manager')})"
    pending_leaves = sum(1 for it in leave_items if it.get("status") == 0 or "pending" in str(it.get("statusName", "")).lower())

    return (
        f"### 📋 Today's Comprehensive Attendance Overview (`{target_date}`)\n\n"
        f"> 🛡️ **Access Scope:** `{role_label}`  \n"
        f"> 📊 **Summary Metrics:** `{len(leave_items)}` on Leave · `{len(wfh_items)}` on WFH · `{pending_leaves}` Pending Approval\n\n"
        f"#### 🏖️ Leaves Today ({len(leave_items)}):\n"
        f"{_format_leave_items(leave_items)}\n\n"
        f"#### 🏠 Work From Home Today ({len(wfh_items)}):\n"
        f"{_format_wfh_items(wfh_items)}"
    )


@mcp.tool()
async def get_employee_profile(auth_token: Optional[str] = None) -> str:
    """Fetch the authenticated employee's name, employee code, role, and department."""
    token = auth_token or get_current_auth_token()
    decoded = JWTHelper.decode_token(token)
    if not decoded:
        return "No active authenticated employee session found."

    name = decoded.get("uname", "Unknown")
    emp_code = decoded.get("empcode", "N/A")
    role = decoded.get("rolename", decoded.get("role", "N/A"))
    company = decoded.get("companyname", "Kryptos")
    branch = decoded.get("branchname", "N/A")
    emp_id = decoded.get("uid", "N/A")

    return (
        f"### 👤 Authenticated Employee Profile\n\n"
        f"- **Employee Name:** **{name}**\n"
        f"- **Employee Code:** `{emp_code}` (Portal UID: `#{emp_id}`)\n"
        f"- **Designation / Role:** {role}\n"
        f"- **Company & Branch:** {company} ({branch})\n"
        f"- **Session Status:** 🟢 Active HRMS Session"
    )

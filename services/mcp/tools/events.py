import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from pathlib import Path
from services.mcp.api_client import api_client
from services.mcp.auth import get_current_auth_token
from services.mcp.instance import mcp

logger = logging.getLogger("hrms-mcp-events")
OFFICIAL_HOLIDAYS_DOC = Path(__file__).resolve().parent.parent.parent.parent / "documents" / "policies" / "official_company_holidays_2026.txt"


OFFICIAL_2026_HOLIDAYS = [
    {"date": "2026-01-01", "day": "Thursday", "holidayName": "New Year's Day", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
    {"date": "2026-01-15", "day": "Thursday", "holidayName": "Pongal", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
    {"date": "2026-01-16", "day": "Friday", "holidayName": "Thiruvalluvar Day", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
    {"date": "2026-01-26", "day": "Monday", "holidayName": "Republic Day", "holidayType": "National Holiday", "shiftType": "Day Shift"},
    {"date": "2026-03-19", "day": "Thursday", "holidayName": "Telugu New Year's Day", "holidayType": "Optional Holiday (Restricted)", "shiftType": "Day Shift"},
    {"date": "2026-04-03", "day": "Friday", "holidayName": "Good Friday", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
    {"date": "2026-04-14", "day": "Tuesday", "holidayName": "Tamil New Year's Day", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
    {"date": "2026-05-01", "day": "Friday", "holidayName": "May Day", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
    {"date": "2026-05-28", "day": "Thursday", "holidayName": "Bakrid", "holidayType": "Optional Holiday (Restricted)", "shiftType": "Day Shift"},
    {"date": "2026-08-15", "day": "Saturday", "holidayName": "Independence Day", "holidayType": "National Holiday", "shiftType": "Day Shift"},
    {"date": "2026-08-26", "day": "Wednesday", "holidayName": "Onam", "holidayType": "Optional Holiday (Restricted)", "shiftType": "Day Shift"},
    {"date": "2026-09-04", "day": "Friday", "holidayName": "Krishna Jayanthi", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
    {"date": "2026-09-10", "day": "Thursday", "holidayName": "Night Shift Special Holiday", "holidayType": "Regional Holiday", "shiftType": "Night Shift Only"},
    {"date": "2026-09-14", "day": "Monday", "holidayName": "Ganesh Chaturthi", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
    {"date": "2026-10-02", "day": "Friday", "holidayName": "Mahatma Gandhi's Birthday", "holidayType": "National Holiday", "shiftType": "Day & Night Shifts"},
    {"date": "2026-10-19", "day": "Monday", "holidayName": "Ayudha Pooja", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
    {"date": "2026-11-09", "day": "Monday", "holidayName": "Deepavali", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
    {"date": "2026-12-25", "day": "Friday", "holidayName": "Christmas", "holidayType": "Regional Holiday", "shiftType": "Day Shift"},
]


@mcp.tool()
async def get_upcoming_holidays(
    year: Optional[int] = None,
    upcoming_only: bool = False,
    auth_token: Optional[str] = None
) -> str:
    """Fetch the company's official public and regional holiday calendar.
    
    Args:
        year: Target year (defaults to current year).
        upcoming_only: Set to True when the employee asks for 'remaining', 'upcoming', 'left', or 'future' holidays. When True, filters out past holidays and returns ONLY holidays occurring on or after today's date. Set to False only when the employee asks for 'all', 'full year', or past holidays.
        auth_token: Optional authentication token.
    """
    token = auth_token or get_current_auth_token()
    today_str = datetime.now().strftime("%Y-%m-%d")
    target_year = year or datetime.now().year
    logger.info(f"MCP Tool executed: get_upcoming_holidays(year={target_year}, upcoming_only={upcoming_only}, today={today_str})")

    holidays = []
    try:
        res = await api_client.get_company_holidays(year=target_year, upcoming_only=upcoming_only, auth_token=token)
        if res.get("success"):
            holidays = res.get("holidays", [])
    except Exception as e:
        logger.warning(f"Live portal holiday lookup failed: {e}")

    # Fallback to official policy catalog if live portal returned empty or 401
    if not holidays:
        holidays = OFFICIAL_2026_HOLIDAYS

    # Filter out excluded / test holidays (e.g. Super Star Birthday)
    holidays = [
        h for h in holidays
        if "super star" not in h.get("holidayName", "").lower()
        and "superstar" not in h.get("holidayName", "").lower()
    ]

    # STRICT FILTERING: When upcoming_only is True, filter out past holidays!
    if upcoming_only:
        holidays = [h for h in holidays if h.get("date", "") >= today_str]

    if not holidays:
        if upcoming_only:
            return f"There are no remaining holidays for the year {target_year} after {today_str}. All declared holidays for this year have concluded."
        return f"No official holidays found for the year {target_year}."

    title = (
        f"### Remaining Company Holidays for {target_year} (as of {today_str})"
        if upcoming_only
        else f"### Official Company Holiday Calendar ({target_year})"
    )

    lines = [
        title,
        "",
        "| Date | Day | Holiday Name | Type | Shift |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]

    for h in holidays:
        dt_str = h.get("date", "")
        day_name = h.get("day", "")
        if not day_name:
            try:
                day_name = datetime.strptime(dt_str, "%Y-%m-%d").strftime("%A")
            except Exception:
                pass
        name = h.get("holidayName", "Holiday")
        htype = h.get("holidayType", "Regional Holiday")
        shift = h.get("shiftType", "Day Shift")
        lines.append(f"| **{dt_str}** | {day_name} | {name} | {htype} | {shift} |")

    return "\n".join(lines)


@mcp.tool()
async def get_company_leave_types(auth_token: Optional[str] = None) -> str:
    """Fetch all active leave types, short codes, and paid/unpaid status configured in the HRMS portal."""
    token = auth_token or get_current_auth_token()
    logger.info("MCP Tool executed: get_company_leave_types()")

    res = await api_client.get_company_leave_types_catalog(auth_token=token)
    if not res.get("success"):
        return f"Unable to fetch leave types from portal: {res.get('error', 'Unknown error')}"

    items = res.get("leave_types", [])
    if not items:
        return "No active leave types found configured in the portal."

    lines = [
        "### Official HRMS Portal Leave Types",
        "",
        "| ID | Code | Leave Type Name | Category | Status |",
        "| :---: | :---: | :--- | :---: | :---: |",
    ]

    for lt in items:
        lid = lt.get("leaveTypeId")
        code = lt.get("shortCode", "")
        name = lt.get("leaveTypeName", "")
        paid = "Paid Leave" if lt.get("isPaidLeave") else "Loss of Pay (Unpaid)"
        status = "Active" if lt.get("isActive", True) else "Inactive"
        lines.append(f"| {lid} | **{code}** | {name} | {paid} | {status} |")

    lines.append("\n*Note: Special leaves such as Spouse Birthday (SB) and Wedding Anniversary (WA) are formally integrated into the leave catalog.*")
    return "\n".join(lines)


@mcp.tool()
async def get_new_joiners(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    auth_token: Optional[str] = None
) -> str:
    """Fetch newly joined employees and onboarding records from the HRMS portal."""
    token = auth_token or get_current_auth_token()
    logger.info(f"MCP Tool executed: get_new_joiners(from_date={from_date}, to_date={to_date})")

    today = datetime.now()
    f_date = from_date or (today - timedelta(days=60)).strftime("%Y-%m-%d")
    t_date = to_date or today.strftime("%Y-%m-%d")

    res = await api_client.get_new_joiners_report(from_date=f_date, to_date=t_date, auth_token=token)
    if not res.get("success"):
        return f"Unable to retrieve new joiners report: {res.get('error', 'Unknown portal error')}"

    data = res.get("data", {})
    items = data.get("items", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])

    if not items:
        return f"No new joiners recorded in the portal between {f_date} and {t_date}. All team onboardings are up to date."

    lines = [
        f"### 🤝 New Joiners Report ({f_date} to {t_date}) (Total: {len(items)})",
        "",
        "| Employee Name | Emp Code | Department | Date of Joining (DOJ) | Status |",
        "| :--- | :---: | :--- | :---: | :---: |",
    ]

    for emp in items:
        name = emp.get("employeeName") or emp.get("candidateName") or emp.get("name", "N/A")
        code = emp.get("empCode") or emp.get("employeeCode", "N/A")
        dept = emp.get("departmentName") or emp.get("department", "General")
        doj = emp.get("doj") or emp.get("dateOfJoining", "N/A")
        lines.append(f"| **{name}** | `{code}` | {dept} | `{doj}` | 🟢 Onboarded |")

    return "\n".join(lines)


@mcp.tool()
async def get_upcoming_celebrations(auth_token: Optional[str] = None) -> str:
    """Fetch milestone celebrations including Birthdays, Work Anniversaries, and Wedding Anniversaries."""
    token = auth_token or get_current_auth_token()
    logger.info("MCP Tool executed: get_upcoming_celebrations()")

    res = await api_client.get_upcoming_celebrations_summary(auth_token=token)
    today_str = res.get("today", datetime.now().strftime("%Y-%m-%d"))

    lines = [
        f"### 🎉 Employee Milestones & Celebrations (as of {today_str})",
        "",
        "> 💌 **Celebrations Policy Overview:** Recognition for personal and professional milestones is automated through Kryptos HRMS.",
        "",
        "#### 🎂 1. Birthdays & Personal Milestones",
        "- **Automated Greetings:** Sent to the employee and displayed on the company portal wall.",
        "- **Special Leave:** Full-time confirmed employees are entitled to **1 day Spouse Birthday Leave (SB)**.",
        "",
        "#### 🏆 2. Work Service Anniversaries",
        "- **Recognition Slabs:** Celebrated at **1 Year**, **3 Years**, **5 Years** (Long Service Award & Plaque), and **10+ Years**.",
        "- **Appreciation:** Digital badge of honor and announcement on the enterprise intranet.",
        "",
        "#### 💍 3. Wedding Anniversaries",
        "- **Special Leave:** Employees are eligible for **1 day Wedding Anniversary Leave (WA)**.",
        "",
        "---",
        "💡 *Employees can send greetings, cards, and appreciation notes via the ESS Event Greetings hub.*",
    ]

    rx = res.get("received_greetings", [])
    if rx:
        lines.append(f"\n*You have received {len(rx)} event greeting(s) from your colleagues on the portal.*")

    return "\n".join(lines)


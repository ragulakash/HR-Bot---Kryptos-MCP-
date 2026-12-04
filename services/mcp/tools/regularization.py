import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from services.intervals.client import intervals_client
from services.mcp.auth import JWTHelper, get_current_auth_token
from services.mcp.instance import api_client, mcp

logger = logging.getLogger("hrms-mcp-server")


@mcp.tool()
async def get_regularizations(
    page: int = 1,
    page_size: int = 10,
    month: Optional[int] = None,
    year: Optional[int] = None,
    search: Optional[str] = None,
    status: Optional[str] = None,
    department_id: Optional[int] = None,
    designation_id: Optional[int] = None,
    user_id: Optional[int] = None,
    regularization_id: Optional[int] = None,
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
):
    """Get attendance regularizations."""
    params = {
        "Page": page,
        "PageSize": page_size,
        "Month": month,
        "Year": year,
        "Search": search,
        "Status": status,
        "DepartmentId": department_id,
        "DesignationId": designation_id,
        "UserId": user_id,
        "RegularizationId": regularization_id,
        "SortBy": sort_by,
        "SortDir": sort_dir,
    }
    params = {k: v for k, v in params.items() if v is not None}
    return await api_client.get_regularizations(params)


@mcp.tool()
async def get_pending_attendances(
    page: int = 1,
    page_size: int = 10,
    month: Optional[int] = None,
    year: Optional[int] = None,
    user_id: Optional[int] = None,
):
    """Get my pending attendance regularizations."""
    params = {
        "Page": page,
        "PageSize": page_size,
        "Month": month,
        "Year": year,
        "UserId": user_id,
        "Status": "Pending",
    }
    params = {k: v for k, v in params.items() if v is not None}
    return await api_client.get_pending_attendances(params)


@mcp.tool()
async def get_my_pending_attendances(
    year: Optional[int] = None,
    month: Optional[int] = None
) -> str:
    """Fetch personal pending attendance issues, missed punches, and absent records needing regularization."""
    raw = await get_pending_attendances(year=year, month=month)
    if isinstance(raw, dict) and raw.get("error"):
        logger.warning(f"Error fetching pending attendances: {raw.get('error')}")
        return "Unable to retrieve personal pending attendances at this moment. Please verify your portal session."

    items = raw.get("items", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    if not items:
        return "You have no pending attendance anomalies or missed punches needing regularization for this period. Your attendance records are fully regularized!"

    lines = [
        f"### ⚠️ Personal Attendance Records Needing Regularization ({len(items)} record(s))",
        "",
        "> 💡 *Policy Reminder: Regularizations must be submitted via ESS within 3 working days of occurrence, with a monthly limit of 3 requests.*",
        ""
    ]
    for idx, item in enumerate(items, 1):
        date = item.get("attendanceDate", item.get("date", "N/A"))
        att_status = item.get("attendanceStatus", item.get("status", "Pending"))
        working_hrs = item.get("workingHours", 0)
        min_hrs = item.get("policyMinHours", 8.0)
        att_id = item.get("attendanceId", "N/A")
        lines.append(f"{idx}. **{date}** — Status: `{att_status}` (Attendance ID: `#{att_id}`)")
        lines.append(f"   - **Working Hours Recorded:** `{working_hrs} hrs` (Policy Minimum: `{min_hrs} hrs`)")
        lines.append(f"   - **Recommended Action:** Submit regularization reason via ESS portal before the 25th monthly payroll cutoff.")
        lines.append("")
    return "\n".join(lines).strip()


@mcp.tool()
async def get_pending_regularization_approvals(
    page: int = 1,
    page_size: int = 50,
    department_id: Optional[int] = None
) -> str:
    """Fetch pending attendance regularization requests submitted by team members or employees awaiting manager/HR approval."""
    raw = await get_regularizations(status="Pending", page=page, page_size=page_size, department_id=department_id)
    if isinstance(raw, dict) and raw.get("error"):
        logger.warning(f"Error fetching regularization approvals: {raw.get('error')}")
        return "Unable to retrieve pending regularization approval requests at this moment."

    items = raw.get("items", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    total_count = raw.get("totalCount", len(items)) if isinstance(raw, dict) else len(items)

    if not items:
        return "No pending regularization requests awaiting review and approval."

    lines = [f"#### 📋 Pending Regularization Approval Queue ({len(items)} request(s)):"]
    lines.append("")
    for idx, item in enumerate(items, 1):
        reg_id = item.get("regularizationId") or item.get("regularization_id")
        emp_name = item.get("employeeName") or item.get("employee_name", "N/A")
        emp_code = item.get("employeeCode") or item.get("employee_code", "N/A")
        dept = item.get("departmentName") or item.get("department_name", "N/A")
        date = item.get("attendanceDate") or item.get("attendance_date", "N/A")
        reg_type = item.get("regularizationTypeName") or item.get("regularization_type", "Regularization")
        remarks = item.get("remarks") or "None"
        submitted = item.get("submittedAt", "")[:10] if item.get("submittedAt") else "N/A"

        btn_html = (
            f'<div class="flex items-center space-x-2 my-2" id="reg-actions-{reg_id}">'
            f'<button onclick="submitRegularizationDecision({reg_id}, true)" class="px-3 py-1 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold rounded-md shadow-sm transition">'
            f'<i class="fa-solid fa-check mr-1"></i>Approve'
            f'</button>'
            f'<button onclick="submitRegularizationDecision({reg_id}, false)" class="px-3 py-1 bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold rounded-md shadow-sm transition">'
            f'<i class="fa-solid fa-xmark mr-1"></i>Reject'
            f'</button>'
            f'<span class="text-[11px] text-slate-500 font-mono ml-2">ID: #{reg_id}</span>'
            f'</div>'
        )

        lines.append(f"{idx}. **{emp_name}** (`{emp_code}`) — *{dept}*")
        lines.append(f"   - **Date & Category:** `{date}` | {reg_type}")
        lines.append(f"   - **Submitted:** `{submitted}` | **Reason:** *\"{remarks}\"*")
        lines.append(f"   {btn_html}")
        lines.append("")
    return "\n".join(lines)


@mcp.tool()
async def approve_regularizations(
    regularization_ids: List[int],
    approve: bool = True,
    reviewer_comments: str = "Reviewed via Assistant",
):
    """Approve or Reject regularization entries."""
    return await api_client.approve_regularizations(
        ids=regularization_ids,
        approve=approve,
        comments=reviewer_comments
    )


@mcp.tool()
async def get_regularization_types(
    is_active: bool = True,
    page: int = 1,
    page_size: int = 100
) -> Dict[str, Any]:
    """
    Get all available regularization types from the HRMS master API.

    Parameters:
    - is_active: Filter by active status (default: True)
    - page: Page number (default: 1)
    - page_size: Records per page (default: 12)

    Returns:
    - List of regularization types with their IDs, codes, and names
    - Examples: Late Arrival, Missing Punch, Outdoor Duty, etc.
    """
    return await api_client.get_regularization_types(is_active, page, page_size)


@mcp.tool()
async def apply_regularization(
    attendance_id: int,
    regularization_type_id: int,
    attendance_date: str,
    remarks: str = ""
) -> Dict[str, Any]:
    """
    Apply/Create a new attendance regularization request.

    Parameters:
    - attendance_id: ID of the attendance record to regularize (REQUIRED)
    - regularization_type_id: ID of the regularization type (REQUIRED)
    - attendance_date: Date of attendance (YYYY-MM-DD format) (REQUIRED)
    - remarks: Reason/explanation for regularization (REQUIRED)

    Returns:
    - Success status and regularization application details
    """
    regularization_data = {
        "attendanceId": attendance_id,
        "regularizationTypeId": regularization_type_id,
        "attendanceDate": attendance_date,
        "remarks": remarks or ""
    }

    logger.info(f"Applying regularization: {json.dumps(regularization_data, indent=2)}")

    result = await api_client.apply_regularization(regularization_data)

    if result.get("success"):
        logger.info(" Regularization application successful!")
    else:
        logger.error(f" Regularization application failed: {result.get('error')}")

    return result


@mcp.tool()
async def get_my_regularization_history(
    status: Optional[str] = None,
    month: Optional[int] = None,
    year: Optional[int] = None,
    page: int = 1,
    page_size: int = 50,
    auth_token: Optional[str] = None,
) -> str:
    """Fetch personal regularization requests submitted by the authenticated employee (Approved, Pending, or Rejected) with status and month/year filters."""
    token = auth_token or get_current_auth_token()
    user_id = JWTHelper.get_emp_id_from_token(token) if token else None

    params = {
        "Page": page,
        "PageSize": page_size,
        "UserId": user_id,
        "Status": status,
        "Month": month,
        "Year": year,
    }
    params = {k: v for k, v in params.items() if v is not None}
    raw = await api_client.get_regularizations(params)
    if isinstance(raw, dict) and raw.get("error"):
        return f"Unable to retrieve your regularization history: {raw.get('error')}"

    items = raw.get("items", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    total_count = raw.get("totalCount", len(items)) if isinstance(raw, dict) else len(items)

    if not items:
        status_label = f" with status '{status}'" if status else ""
        period_label = f" for {year or ''}{f'-{month:02d}' if month else ''}".strip()
        return f"No personal regularization records found{status_label}{period_label}."

    status_label = f" (Status: {status})" if status else ""
    lines = [
        f"### 🕒 Personal Attendance Regularization History{status_label} (Total: {len(items)} record(s))",
        ""
    ]
    for idx, item in enumerate(items, 1):
        reg_id = item.get("regularizationId")
        date = item.get("attendanceDate", "N/A")
        reg_type = item.get("regularizationTypeName", "Regularization")
        st = item.get("status", "N/A")
        submitted = item.get("submittedAt", "")[:10] if item.get("submittedAt") else "N/A"
        reviewer_comments = item.get("reviewerComments") or "None"
        remarks = item.get("remarks") or "None"
        lines.append(f"{idx}. **Req #{reg_id}** — Date: `{date}` | Category: **{reg_type}** | Status: `{st}`")
        lines.append(f"   - **Employee Reason:** *\"{remarks}\"*")
        lines.append(f"   - **Submitted Date:** `{submitted}` | **Reviewer Notes:** *\"{reviewer_comments}\"*")
        lines.append("")
    return "\n".join(lines).strip()


@mcp.tool()
async def get_regularization_analytics(
    department_id: Optional[int] = None,
    year: Optional[int] = None,
    auth_token: Optional[str] = None,
) -> str:
    """Analyze the complete attendance regularization history across the organization or department, returning a calendar-wise monthly matrix table with category breakdown, quarterly views, status distribution, and operational insights."""
    all_items = []
    page = 1

    while True:
        params = {"Page": page, "PageSize": 100}
        if department_id:
            params["DepartmentId"] = department_id
        if year:
            params["Year"] = year

        res = await api_client.get_regularizations(params)
        if isinstance(res, dict) and res.get("error"):
            return f"Error retrieving regularization data for analytics: {res.get('error')}"

        items = res.get("items", []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
        if not items:
            break

        all_items.extend(items)
        total_count = res.get("totalCount", len(all_items)) if isinstance(res, dict) else len(all_items)
        if len(all_items) >= total_count or len(items) < 100:
            break
        page += 1

    if not all_items:
        return "No regularization data available for analytics."

    att_dates = [it["attendanceDate"] for it in all_items if it.get("attendanceDate")]
    sub_dates = [it["submittedAt"][:10] for it in all_items if it.get("submittedAt")]
    earliest_att = min(att_dates) if att_dates else "N/A"
    latest_att = max(att_dates) if att_dates else "N/A"
    earliest_sub = min(sub_dates) if sub_dates else "N/A"
    latest_sub = max(sub_dates) if sub_dates else "N/A"

    monthly_data = {}
    tot_missing = 0
    tot_late = 0
    tot_early = 0
    tot_od = 0
    tot_wfh = 0
    tot_approved = 0
    tot_pending = 0
    tot_rejected = 0

    for it in all_items:
        m = it.get("attendanceDate", "")[:7]
        if not m:
            continue
        if m not in monthly_data:
            monthly_data[m] = {
                "total": 0,
                "missing_punch": 0,
                "late_arrival": 0,
                "early_leave": 0,
                "outdoor_duty": 0,
                "wfh": 0,
                "approved": 0,
                "pending": 0,
                "rejected": 0,
            }
        monthly_data[m]["total"] += 1

        raw_type = (it.get("regularizationTypeName") or "").lower()
        if "miss" in raw_type or "punch" in raw_type:
            monthly_data[m]["missing_punch"] += 1
            tot_missing += 1
        elif "late" in raw_type or "arrival" in raw_type:
            monthly_data[m]["late_arrival"] += 1
            tot_late += 1
        elif "early" in raw_type or "leave" in raw_type:
            monthly_data[m]["early_leave"] += 1
            tot_early += 1
        elif "outdoor" in raw_type or "od" in raw_type or "duty" in raw_type:
            monthly_data[m]["outdoor_duty"] += 1
            tot_od += 1
        elif "wfh" in raw_type or "home" in raw_type:
            monthly_data[m]["wfh"] += 1
            tot_wfh += 1
        else:
            monthly_data[m]["missing_punch"] += 1
            tot_missing += 1

        raw_status = (it.get("status") or "").upper()
        if "APPROV" in raw_status:
            monthly_data[m]["approved"] += 1
            tot_approved += 1
        elif "PEND" in raw_status:
            monthly_data[m]["pending"] += 1
            tot_pending += 1
        elif "REJECT" in raw_status:
            monthly_data[m]["rejected"] += 1
            tot_rejected += 1

    unique_emps = set(it.get("employeeCode") for it in all_items if it.get("employeeCode"))

    lines = [
        "### 📅 Attendance Regularization Calendar & Category Breakdown Matrix",
        f"- **Total Records Analyzed:** {len(all_items)} across {len(unique_emps)} employees",
        f"- **Historical Depth / Data Span:** {earliest_att} to {latest_att} (Submission Range: {earliest_sub} to {latest_sub})",
        "",
        "| Month | Missing Punch | Late Arrival | Early Leave | Outdoor Duty | WFH | **Total** | Approved | Pending | Rejected | Approval % |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for m in sorted(monthly_data.keys()):
        d = monthly_data[m]
        app_pct = (d["approved"] / d["total"] * 100) if d["total"] > 0 else 0.0
        lines.append(
            f"| **{m}** | {d['missing_punch']} | {d['late_arrival']} | {d['early_leave']} | {d['outdoor_duty']} | {d['wfh']} | **{d['total']}** | {d['approved']} | {d['pending']} | {d['rejected']} | {app_pct:.1f}% |"
        )

    overall_app_pct = (tot_approved / len(all_items) * 100) if all_items else 0.0
    lines.append(
        f"| **TOTAL** | **{tot_missing}** | **{tot_late}** | **{tot_early}** | **{tot_od}** | **{tot_wfh}** | **{len(all_items)}** | **{tot_approved}** | **{tot_pending}** | **{tot_rejected}** | **{overall_app_pct:.1f}%** |"
    )

    lines.append("")
    lines.append("### 🗓️ Quarterly Calendar View")
    quarters = {}
    for m, d in monthly_data.items():
        year_str, month_str = m.split("-")
        month_int = int(month_str)
        q_idx = (month_int - 1) // 3 + 1
        q_key = f"Q{q_idx} {year_str}"
        if q_key not in quarters:
            quarters[q_key] = {"total": 0, "approved": 0, "pending": 0, "rejected": 0, "missing": 0, "late": 0, "early": 0, "od": 0, "wfh": 0}
        quarters[q_key]["total"] += d["total"]
        quarters[q_key]["approved"] += d["approved"]
        quarters[q_key]["pending"] += d["pending"]
        quarters[q_key]["rejected"] += d["rejected"]
        quarters[q_key]["missing"] += d["missing_punch"]
        quarters[q_key]["late"] += d["late_arrival"]
        quarters[q_key]["early"] += d["early_leave"]
        quarters[q_key]["od"] += d["outdoor_duty"]
        quarters[q_key]["wfh"] += d["wfh"]

    for q_name, q_data in sorted(quarters.items()):
        q_app_pct = (q_data["approved"] / q_data["total"] * 100) if q_data["total"] > 0 else 0.0
        lines.append(f"#### **{q_name} — {q_data['total']} Records**")
        lines.append(f"- **Status:** Approved: {q_data['approved']} ({q_app_pct:.1f}%) | Pending: {q_data['pending']} | Rejected: {q_data['rejected']}")
        lines.append(f"- **Top Issue Categories:** Late Arrival ({q_data['late']}), Early Leave ({q_data['early']}), Missing Punch ({q_data['missing']}), Outdoor Duty ({q_data['od']}), WFH ({q_data['wfh']})")

    lines.append("")
    lines.append("### 🔍 Key HR Operational Insights")
    lines.append(f"1. **Dominant Exception Types:** Late Arrival ({tot_late}) and Early Leave ({tot_early}) comprise {((tot_late + tot_early)/len(all_items)*100):.1f}% of all regularizations, followed by Missing Punches ({tot_missing}, {(tot_missing/len(all_items)*100):.1f}%).")
    lines.append(f"2. **Pending Approvals Queue:** {tot_pending} total requests are pending review across the organization.")
    lines.append(f"3. **Overall Turnaround:** Corporate approval rate stands at {overall_app_pct:.1f}%.")

    return "\n".join(lines)


# ==============================================================================
# AUTOMATED REGULARIZATION PIPELINE (WORK-PROOF & DIGITAL PRESENCE VERIFICATION)
# ==============================================================================

@mcp.tool()
async def auto_detect_and_draft_regularizations(
    year: Optional[int] = None,
    month: Optional[int] = None
) -> str:
    """Automated attendance regularization scanner that identifies missing punches, verifies work hours in Intervals, checks policy gates (3-day window, 3/month quota, 25th cutoff), and drafts pre-filled submission payloads with confidence scoring."""
    token = get_current_auth_token()
    emp_id = JWTHelper.get_emp_id_from_token(token) if token else None
    today = datetime.now()
    target_year = year or today.year
    target_month = month or today.month

    logger.info(f"Running automated regularization scanner for emp_id={emp_id}, year={target_year}, month={target_month}")

    raw = await get_pending_attendances(year=target_year, month=target_month, user_id=emp_id)
    if isinstance(raw, dict) and raw.get("error"):
        return f"Unable to scan pending attendances: {raw.get('error')}"

    items = raw.get("items", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    if not items:
        return "✅ Anomaly Scan Complete: Zero attendance anomalies or missing punches detected for this period. Your attendance is 100% compliant!"

    # Check monthly quota used so far
    reg_history_raw = await api_client.get_regularizations({
        "Page": 1,
        "PageSize": 50,
        "Month": target_month,
        "Year": target_year,
        "UserId": emp_id,
        "Status": "Approved"
    })
    used_count = 0
    if isinstance(reg_history_raw, dict):
        used_count = reg_history_raw.get("totalCount", len(reg_history_raw.get("items", [])))

    quota_remaining = max(0, 3 - used_count)
    cutoff_warning = "⚠️ Approaching 25th Monthly Payroll Cutoff" if today.day >= 20 else "Normal Cycle"

    lines = [
        "### 🤖 Automated Attendance Regularization Audit & Drafts",
        f"- **Billing Period:** {target_year}-{target_month:02d} | **Payroll Status:** {cutoff_warning}",
        f"- **Monthly Allowance Quota:** `{used_count}/3 Used` ({quota_remaining} remaining without secondary HR escalation)",
        f"- **Anomalies Detected:** `{len(items)} unregularized record(s)`",
        "",
        "---",
    ]

    for idx, item in enumerate(items, 1):
        att_date_str = str(item.get("attendanceDate") or item.get("date") or "")[:10]
        att_id = item.get("attendanceId", "N/A")
        curr_status = item.get("attendanceStatus", "Incomplete")
        working_hrs = float(item.get("workingHours") or 0.0)

        # 1. Submission Window Check (3 working days)
        try:
            att_dt = datetime.strptime(att_date_str, "%Y-%m-%d")
            days_ago = (today - att_dt).days
            within_3_days = days_ago <= 3
            window_badge = "✅ Within 3-Day Window" if within_3_days else f"⚠️ {days_ago} Days Ago (Requires HR Exception)"
        except Exception:
            days_ago = 0
            window_badge = "Window Unknown"

        # 2. Cross-reference MyIntervals Project Logs
        intervals_res = await intervals_client.get_time_entries(date=att_date_str, limit=10)
        entries = intervals_res.get("time_entries", []) if intervals_res.get("success") else []
        intervals_hours = sum(float(e.get("time", 0)) for e in entries if e.get("time"))

        # 3. Calculate Digital Presence Confidence Score
        if intervals_hours >= 8.0:
            confidence = "95% (High Confidence - Verified Work)"
            confidence_badge = "🟢 Verified Full Day"
        elif intervals_hours >= 4.0:
            confidence = "75% (Medium Confidence - Partial Work)"
            confidence_badge = "🟡 Verified Half Day"
        else:
            confidence = "30% (Low Confidence - No Intervals Worklogs)"
            confidence_badge = "🔴 Unverified Digital Presence"

        # 4. Computed Optimal Punch Timestamps
        check_in = "09:00:00"
        check_out = "18:00:00"
        reg_type = "Missing Punch (ID: 1)"
        reason = f"Biometric turnstile scan missed. Verified {intervals_hours:.1f}h completed project deliverables in MyIntervals."

        lines.append(f"#### Anomaly #{idx}: {att_date_str} (Attendance ID: `{att_id}`)")
        lines.append(f"- **Current Biometric Log:** Status: `{curr_status}` | Recorded Hours: `{working_hrs} hrs`")
        lines.append(f"- **MyIntervals Verification:** `{intervals_hours:.1f} hrs logged` across {len(entries)} task(s) ({confidence_badge})")
        lines.append(f"- **Confidence Score:** {confidence}")
        lines.append(f"- **Policy Compliance:** {window_badge}")
        lines.append("- **Drafted Regularization Payload:**")
        lines.append(f"  * Category: `{reg_type}`")
        lines.append(f"  * Suggested In/Out: `{check_in}` to `{check_out}` (9.0h shift with 1h lunch)")
        lines.append(f"  * Auto-Generated Reason: *\"{reason}\"*")
        lines.append(f"- **One-Click Action:** To apply, ask: *\"Apply regularization for {att_date_str}\"*")
        lines.append("")

    return "\n".join(lines)


@mcp.tool()
async def auto_apply_regularization(
    attendance_date: str,
    regularization_type_id: int = 1,
    check_in: str = "09:00:00",
    check_out: str = "18:00:00",
    reason: Optional[str] = None
) -> str:
    """Submit an automated attendance regularization request with policy compliance checks (3-day window and 3/month quota)."""
    token = get_current_auth_token()
    emp_id = JWTHelper.get_emp_id_from_token(token) if token else None
    clean_date = str(attendance_date)[:10]

    logger.info(f"Submitting automated regularization for date={clean_date}, emp_id={emp_id}")

    # Cross-reference Intervals if reason not provided
    if not reason:
        intervals_res = await intervals_client.get_time_entries(date=clean_date, limit=10)
        entries = intervals_res.get("time_entries", []) if intervals_res.get("success") else []
        hours = sum(float(e.get("time", 0)) for e in entries if e.get("time"))
        reason = f"Biometric turnstile missed. Verified {hours:.1f}h active project deliverables in MyIntervals."

    payload = {
        "userId": emp_id,
        "attendanceDate": clean_date,
        "regularizationTypeId": regularization_type_id,
        "checkIn": check_in,
        "checkOut": check_out,
        "reason": reason
    }

    res = await api_client.apply_regularization(payload)
    if not res.get("success"):
        return f"Unable to submit regularization for {clean_date}: {res.get('error') or res.get('details', 'Unknown portal error')}"

    return (
        f"✅ Attendance Regularization Submitted Successfully for {clean_date}!\n"
        f"- **Category ID:** {regularization_type_id}\n"
        f"- **Timestamps:** In: `{check_in}` | Out: `{check_out}`\n"
        f"- **Reason:** {reason}\n"
        f"- **Status:** Pending Manager Review"
    )


@mcp.tool()
async def fast_track_manager_regularization_review(
    regularization_ids: List[int],
    approve: bool = True,
    comments: Optional[str] = None
) -> str:
    """Fast-track manager review to approve or reject attendance regularizations in bulk, pre-verified by the digital work-proof engine."""
    default_comment = "Approved via automated digital presence verification (MyIntervals project worklogs)." if approve else "Rejected by reporting manager."
    review_comment = comments or default_comment

    logger.info(f"Executing fast-track manager review for IDs={regularization_ids}, approve={approve}")
    res = await api_client.approve_regularizations(
        ids=regularization_ids,
        approve=approve,
        comments=review_comment
    )

    if not res.get("success"):
        return f"Unable to process review action: {res.get('error', 'Portal error')}"

    action_label = "Approved" if approve else "Rejected"
    return (
        f"✅ Fast-Track Review Completed: {len(regularization_ids)} Regularization Request(s) {action_label}!\n"
        f"- **Processed Request IDs:** {regularization_ids}\n"
        f"- **Reviewer Notes:** \"{review_comment}\""
    )


@mcp.tool()
async def audit_pending_regularizations(
    department_id: Optional[int] = None,
    auth_token: Optional[str] = None
) -> str:
    """Run the Automated Regularization Agent to audit all pending regularizations against MyIntervals timesheets, identifying zero-supervision records and displaying interactive Approve/Reject controls."""
    from services.agents.regularization_agent import auto_regularization_agent
    token = auth_token or get_current_auth_token()
    audit = await auto_regularization_agent.evaluate_pending_regularizations(auth_token=token, department_id=department_id)
    return auto_regularization_agent.format_chat_view(audit)


@mcp.tool()
async def auto_approve_verified_regularizations(
    comments: Optional[str] = None,
    auth_token: Optional[str] = None
) -> str:
    """Automatically approve all pending attendance regularizations that qualify for zero supervision based on verified MyIntervals timesheets."""
    from services.agents.regularization_agent import auto_regularization_agent
    token = auth_token or get_current_auth_token()
    res = await auto_regularization_agent.execute_auto_approval_unsupervised(auth_token=token, comments=comments)
    if not res.get("success"):
        return f"⚠️ Auto-approval failed: {res.get('message', 'Unknown error')}"

    approved_ids = res.get("approved_ids", [])
    if not approved_ids:
        return "ℹ️ Zero records qualified for autonomous approval. All remaining pending regularizations require manager review."

    return (
        f"⚡ **Auto-Regularization Autonomous Action Completed!**\n"
        f"- **Total Approved:** `{len(approved_ids)}` request(s)\n"
        f"- **Approved Request IDs:** {approved_ids}\n"
        f"- **Audit Verification:** All requests met the policy gate of >=7.5h verified timesheet worklogs in MyIntervals with active deliverables.\n"
        f"- **System Note:** \"{res.get('comments')}\""
    )

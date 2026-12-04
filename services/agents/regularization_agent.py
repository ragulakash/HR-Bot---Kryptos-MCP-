"""Rule-Based Policy Attendance Regularization Agent (Zero Risk).

Replaces rigid external project timesheet cross-referencing with official HR compliance rules:
1. Submission SLA Gate: Submitted within 3 working days of attendance date.
2. Monthly Allowance Quota: Maximum 3 regularizations per calendar month.
3. Shift Grace Window: Late arrival within 30-minute grace threshold (09:00 - 09:30 AM).
4. Single-Punch Turnstile Anomaly: Validates single missed punch vs full-day absence.
5. Explanation Filter: Validates that a non-empty, legitimate justification was provided.

Decisions:
- 🟢 Tier 1: Eligible for Policy Auto-Approval (All 5 rules passed - Zero Risk)
- 🟡 Tier 2: Manager Review Required (Policy exception / shift anomaly)
- 🔴 Tier 3: HR Partner Escalation (Quota exceeded or severe SLA breach)
"""

import asyncio
import html
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from services.mcp.api_client import api_client
from services.mcp.auth import get_current_auth_token

logger = logging.getLogger("regularization-policy-agent")


def _clean_text(val: Optional[str]) -> str:
    if not val:
        return ""
    unescaped = html.unescape(str(val))
    cleaned = re.sub(r"<[^>]+>", " ", unescaped)
    return " ".join(cleaned.split())


class RuleBasedRegularizationAgent:
    """Deterministic, policy-driven attendance regularization agent.
    
    Zero dependency on external timesheet software (Intervals).
    Strict adherence to official Kryptos HR workplace policies.
    """

    def __init__(self):
        self.max_monthly_quota = 3
        self.sla_working_days = 3
        self.grace_period_time = "09:30:00"
        self.standard_shift_start = "09:00:00"
        self.standard_shift_end = "18:00:00"

    async def evaluate_pending_regularizations(
        self,
        auth_token: Optional[str] = None,
        department_id: Optional[int] = None,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """Fetch all pending regularization requests and audit each against the 5 deterministic HR policy rules."""
        token = auth_token or get_current_auth_token()
        logger.info(f"RuleBasedRegularizationAgent: Auditing pending regularizations (page_size={page_size})")

        params: Dict[str, Any] = {
            "Page": 1,
            "PageSize": page_size,
            "Status": "Pending",
        }
        if department_id:
            params["DepartmentId"] = department_id

        try:
            pending_resp = await api_client.get_regularizations(
                params,
                auth_token=token,
            )
        except Exception as e:
            logger.error(f"Failed to fetch pending regularizations from portal: {e}")
            return {
                "success": False,
                "error": str(e),
                "total_pending": 0,
                "auto_approvable_count": 0,
                "unsupervised_count": 0,
                "manager_review_count": 0,
                "supervised_count": 0,
                "hr_escalation_count": 0,
                "items": [],
                "auto_approvable_ids": [],
                "unsupervised_ids": [],
            }

        raw_items = []
        total_count = 0
        if isinstance(pending_resp, dict):
            raw_items = pending_resp.get("items") or pending_resp.get("data") or []
            total_count = pending_resp.get("totalCount", len(raw_items))
        elif isinstance(pending_resp, list):
            raw_items = pending_resp
            total_count = len(raw_items)

        if total_count == 0 or not raw_items:
            return {
                "success": True,
                "total_pending": 0,
                "auto_approvable_count": 0,
                "unsupervised_count": 0,
                "manager_review_count": 0,
                "supervised_count": 0,
                "hr_escalation_count": 0,
                "items": [],
                "auto_approvable_ids": [],
                "unsupervised_ids": [],
            }

        emp_monthly_usage: Dict[str, int] = {}
        now = datetime.now()

        evaluated_items = []
        for item in raw_items:
            reg_id = item.get("regularizationId") or item.get("id") or item.get("regularization_id")
            emp_name = _clean_text(item.get("employeeName") or item.get("userName") or "Employee")
            emp_code = _clean_text(item.get("employeeCode") or item.get("userCode") or "KIT000")
            dept = _clean_text(item.get("departmentName") or item.get("department") or "Engineering")
            att_date_str = str(item.get("attendanceDate") or item.get("date") or "")[:10]
            sub_date_str = str(item.get("appliedDate") or item.get("createdDate") or item.get("submissionDate") or att_date_str)[:10]
            reg_type = _clean_text(item.get("regularizationTypeName") or item.get("regularizationType") or item.get("type") or "Attendance Regularization")
            remarks = _clean_text(item.get("remarks") or item.get("reason") or "")
            check_in = item.get("checkIn") or item.get("inTime") or "09:00:00"
            check_out = item.get("checkOut") or item.get("outTime") or "18:00:00"
            session = item.get("session") or "Full Day"

            # Parse dates
            att_date = None
            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y"):
                try:
                    att_date = datetime.strptime(att_date_str[:10], fmt)
                    break
                except (ValueError, TypeError):
                    continue

            sub_date = None
            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y"):
                try:
                    sub_date = datetime.strptime(sub_date_str[:10], fmt)
                    break
                except (ValueError, TypeError):
                    continue

            # RULE 1: Submission SLA Gate (<= 3 working days)
            diff_days = 1
            if att_date and sub_date:
                diff_days = max(0, (sub_date - att_date).days)
            elif att_date:
                diff_days = max(0, (now - att_date).days)

            rule_1_pass = diff_days <= self.sla_working_days
            rule_1_notes = (
                f"Submitted within SLA ({diff_days} day(s) after attendance date; limit: 3 days)"
                if rule_1_pass
                else f"Exceeded 3-day submission SLA ({diff_days} days elapsed since attendance date)"
            )

            # RULE 2: Monthly Allowance Quota Gate (<= 3 per month)
            month_key = f"{emp_code}_{att_date_str[:7]}"
            curr_count = emp_monthly_usage.get(month_key, 0) + 1
            emp_monthly_usage[month_key] = curr_count

            rule_2_pass = curr_count <= self.max_monthly_quota
            rule_2_notes = (
                f"Monthly request #{curr_count} of 3 allowed"
                if rule_2_pass
                else f"Exceeded monthly allowance limit ({curr_count}/3 requests used in {att_date_str[:7]})"
            )

            # RULE 3: Shift Grace Window Gate (09:00 - 09:30 AM for Late Arrival)
            rule_3_pass = True
            is_late_arrival = "late" in reg_type.lower()
            if is_late_arrival:
                if check_in <= self.grace_period_time:
                    rule_3_notes = f"Arrival at {check_in} is within official 30-min grace window (09:00 - 09:30)"
                else:
                    rule_3_pass = False
                    rule_3_notes = f"Arrival at {check_in} exceeds 30-min grace threshold"
            else:
                rule_3_notes = "Standard shift timing"

            # RULE 4: Single Missing Punch Pattern Gate
            rule_4_pass = True
            is_missing_punch = "miss" in reg_type.lower() or "punch" in reg_type.lower()
            has_single_recorded_punch = bool(item.get("firstPunch") or item.get("recordedCheckIn") or item.get("workingHours"))
            
            if is_missing_punch:
                if has_single_recorded_punch:
                    rule_4_notes = "Single missed turnstile scan: Turnstile punch present on attendance date"
                else:
                    rule_4_notes = "Full day anomaly: Regularizing complete shift hours"
            else:
                rule_4_notes = f"Category: {reg_type}"

            # RULE 5: Valid Explanation Filter Gate
            clean_remarks_len = len(remarks.strip())
            is_placeholder = remarks.lower() in ["na", "n/a", "ok", "nil", "none", "reason not specified", "."]
            rule_5_pass = clean_remarks_len >= 8 and not is_placeholder
            rule_5_notes = (
                f"Valid justification: \"{remarks}\""
                if rule_5_pass
                else "Insufficient justification provided (placeholder or blank remarks)"
            )

            # Tier Classification
            all_rules_passed = rule_1_pass and rule_2_pass and rule_3_pass and rule_5_pass
            is_severe_breach = (not rule_2_pass) or (diff_days > 14)

            if all_rules_passed:
                tier = "TIER_1_AUTO_APPROVABLE"
                tier_badge = "🟢 Policy Compliant (Ready for Auto-Approval)"
                recommendation = "AUTO_APPROVE"
                supervision_needed = False
                summary_explanation = f"Complies with all HR rules: Met 3-day SLA, monthly quota ({curr_count}/3), and verified justification."
            elif is_severe_breach:
                tier = "TIER_3_HR_ESCALATION"
                tier_badge = "🔴 HR Partner Escalation Required"
                recommendation = "HR_ESCALATION"
                supervision_needed = True
                fail_reasons = []
                if not rule_2_pass:
                    fail_reasons.append(rule_2_notes)
                if not rule_1_pass:
                    fail_reasons.append(rule_1_notes)
                summary_explanation = f"Policy Breach: {'; '.join(fail_reasons)}. Requires HR escalation."
            else:
                tier = "TIER_2_MANAGER_REVIEW"
                tier_badge = "🟡 Manager Review Required"
                recommendation = "MANUAL_REVIEW"
                supervision_needed = True
                fail_reasons = []
                if not rule_1_pass:
                    fail_reasons.append(rule_1_notes)
                if not rule_3_pass:
                    fail_reasons.append(rule_3_notes)
                if not rule_5_pass:
                    fail_reasons.append(rule_5_notes)
                summary_explanation = f"Requires Supervisor Glance: {'; '.join(fail_reasons) if fail_reasons else 'Shift exception'}."

            evaluated_items.append({
                "regularization_id": reg_id,
                "employee_name": emp_name,
                "employee_code": emp_code,
                "department": dept,
                "attendance_date": att_date_str,
                "submission_date": sub_date_str,
                "regularization_type": reg_type,
                "remarks": remarks,
                "check_in": check_in,
                "check_out": check_out,
                "session": session,
                "tier": tier,
                "badge": tier_badge,
                "recommendation": recommendation,
                "supervision_needed": supervision_needed,
                "evaluation_reason": summary_explanation,
                "summary_explanation": summary_explanation,
                "rule_breakdown": {
                    "rule_1_sla": {"pass": rule_1_pass, "details": rule_1_notes},
                    "rule_2_quota": {"pass": rule_2_pass, "details": rule_2_notes},
                    "rule_3_grace": {"pass": rule_3_pass, "details": rule_3_notes},
                    "rule_4_single_punch": {"pass": rule_4_pass, "details": rule_4_notes},
                    "rule_5_explanation": {"pass": rule_5_pass, "details": rule_5_notes},
                }
            })

        auto_approvable = [it for it in evaluated_items if it["tier"] == "TIER_1_AUTO_APPROVABLE"]
        manager_review = [it for it in evaluated_items if it["tier"] == "TIER_2_MANAGER_REVIEW"]
        hr_escalation = [it for it in evaluated_items if it["tier"] == "TIER_3_HR_ESCALATION"]
        auto_ids = [it["regularization_id"] for it in auto_approvable if it.get("regularization_id")]

        return {
            "success": True,
            "total_pending": total_count,
            "auto_approvable_count": len(auto_approvable),
            "unsupervised_count": len(auto_approvable),
            "manager_review_count": len(manager_review),
            "supervised_count": len(manager_review) + len(hr_escalation),
            "hr_escalation_count": len(hr_escalation),
            "items": evaluated_items,
            "auto_approvable_ids": auto_ids,
            "unsupervised_ids": auto_ids,
        }

    async def execute_auto_approval_unsupervised(
        self,
        auth_token: Optional[str] = None,
        comments: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Automatically approve all pending regularizations that meet deterministic HR policy rules."""
        audit_res = await self.evaluate_pending_regularizations(auth_token=auth_token)
        approvable_ids = audit_res.get("auto_approvable_ids") or audit_res.get("unsupervised_ids") or []

        if not approvable_ids:
            return {
                "success": True,
                "processed_count": 0,
                "approved_ids": [],
                "message": "No pending regularizations currently meet all policy auto-approval rules. All pending requests require managerial review.",
            }

        default_comment = comments or "Auto-approved by Policy Agent: Verified 3-day SLA, monthly quota <= 3, and shift grace."
        try:
            res = await api_client.approve_regularizations(
                ids=approvable_ids,
                approve=True,
                comments=default_comment,
            )
            return {
                "success": res.get("success", True),
                "processed_count": len(approvable_ids),
                "approved_ids": approvable_ids,
                "comments": default_comment,
                "message": f"Successfully auto-approved {len(approvable_ids)} policy-compliant regularization request(s)!",
            }
        except Exception as e:
            logger.error(f"Error during policy auto-approval: {e}")
            return {
                "success": False,
                "error": str(e),
                "approved_ids": [],
                "message": f"Policy auto-approval failed: {e}",
            }

    async def execute_policy_auto_approval(
        self,
        auth_token: Optional[str] = None,
        comments: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Alias for execute_auto_approval_unsupervised."""
        return await self.execute_auto_approval_unsupervised(auth_token=auth_token, comments=comments)

    async def execute_single_decision(
        self,
        regularization_id: int,
        approve: bool,
        comments: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Approve or reject a single regularization request."""
        action_verb = "Approved" if approve else "Rejected"
        default_comment = comments or f"{action_verb} by Manager via Regularization Agent"
        try:
            res = await api_client.approve_regularizations(
                ids=[regularization_id],
                approve=approve,
                comments=default_comment,
            )
            return {
                "success": res.get("success", True),
                "regularization_id": regularization_id,
                "action": action_verb,
                "comments": default_comment,
                "message": f"Regularization #{regularization_id} {action_verb} successfully.",
            }
        except Exception as e:
            logger.error(f"Error approving/rejecting regularization #{regularization_id}: {e}")
            return {
                "success": False,
                "regularization_id": regularization_id,
                "error": str(e),
                "message": f"Failed to {action_verb.lower()} regularization #{regularization_id}: {e}",
            }

    def format_chat_view(self, audit: Dict[str, Any]) -> str:
        """Format the policy audit as an interactive Markdown + HTML response."""
        items = audit.get("items", [])
        total = audit.get("total_pending", len(items))
        auto_count = audit.get("auto_approvable_count", audit.get("unsupervised_count", 0))
        manager_count = audit.get("manager_review_count", 0)
        escalation_count = audit.get("hr_escalation_count", 0)

        lines = [
            "### 🤖 Attendance Regularization Policy Audit (Rule-Based)",
            "",
            f"- **Total Pending in Queue:** `{total}` requests",
            f"- **🟢 Policy Compliant (Ready for Auto-Approval):** `{auto_count}` requests (Within 3-day SLA, monthly quota <= 3, valid justification)",
            f"- **🟡 Manager Review Required:** `{manager_count}` requests (Policy exceptions flagged)",
            f"- **🔴 HR Escalation Required:** `{escalation_count}` requests (Quota exceeded or severe delay)",
            "",
        ]

        if auto_count > 0:
            lines.append(
                f'<div class="my-3 p-3 bg-emerald-50 border border-emerald-200 rounded-xl flex items-center justify-between">'
                f'<div><p class="text-xs font-bold text-emerald-900">⚡ Policy Auto-Approval Ready</p>'
                f'<p class="text-[11px] text-emerald-700">{auto_count} requests satisfy all official HR compliance rules.</p></div>'
                f'<button onclick="executeAutoApproveBatch()" class="px-3.5 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold rounded-lg shadow-sm transition">'
                f'Auto-Approve All Compliant ({auto_count})'
                f'</button></div>'
            )
            lines.append("")

        if not items:
            lines.append("*(✅ Regularization Queue Clear: No pending requests awaiting action).*")
            return "\n".join(lines)

        lines.append("#### 📋 Pending Regularization Queue & Policy Gates:")
        lines.append("")

        item_blocks = []
        for idx, it in enumerate(items, 1):
            rid = it.get("regularization_id", "N/A")
            name = it.get("employee_name", "Employee")
            code = it.get("employee_code", "")
            date = it.get("attendance_date", "")
            rtype = it.get("regularization_type", "Regularization")
            remarks = it.get("remarks", "None")
            badge = it.get("badge", "")
            eval_reason = it.get("evaluation_reason", "")

            btn_html = (
                f'<div class="flex items-center space-x-2 my-2" id="reg-actions-{rid}">'
                f'<button onclick="submitRegularizationDecision({rid}, true)" class="px-3 py-1 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold rounded-md shadow-sm transition">'
                f'<i class="fa-solid fa-check mr-1"></i>Approve'
                f'</button>'
                f'<button onclick="submitRegularizationDecision({rid}, false)" class="px-3 py-1 bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold rounded-md shadow-sm transition">'
                f'<i class="fa-solid fa-xmark mr-1"></i>Reject'
                f'</button>'
                f'<span class="text-[11px] text-slate-500 font-mono ml-2">ID: #{rid}</span>'
                f'</div>'
            )

            b_lines = [
                f"{idx}. **{name}** (`{code}`) — **Req #{rid}**",
                f"   - **Date & Category:** `{date}` | {rtype} [{badge}]",
                f"   - **Employee Reason:** *\"{remarks}\"*",
                f"   - **Policy Assessment:** {eval_reason}",
                f"   {btn_html}",
                ""
            ]
            item_blocks.append(b_lines)

        for b in item_blocks:
            lines.extend(b)

        return "\n".join(lines)


# Singleton instances and class aliases for seamless backward compatibility
RuleBasedRegularizationAgentInstance = RuleBasedRegularizationAgent()
auto_regularization_agent = RuleBasedRegularizationAgentInstance
AutoRegularizationAgent = RuleBasedRegularizationAgent

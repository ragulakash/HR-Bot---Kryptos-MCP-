import asyncio
import html
import logging
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from services.intervals.client import intervals_client
from services.mcp.api_client import api_client
from services.mcp.auth import get_current_auth_token
from services.mcp.instance import mcp
from utils.auth_helper import JWTHelper as GlobalJWTHelper

logger = logging.getLogger("hrms-mcp-summary")


def _clean_text(text: Optional[str]) -> str:
    if not text:
        return ""
    unescaped = html.unescape(text)
    cleaned = re.sub(r"<[^>]+>", " ", unescaped)
    return " ".join(cleaned.split())


def _format_project_html_card(
    idx: int,
    p_name: str,
    p_id: Any,
    proj_summary: str,
    client: str,
    billable: str,
    start: str,
    tasks: List[Dict[str, Any]],
    worklogs: List[Dict[str, Any]],
    proj_milestones: List[Dict[str, Any]],
) -> str:
    billable_badge = (
        '<span class="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">Billable</span>'
        if billable == "Billable"
        else '<span class="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 border border-slate-200">Non-billable</span>'
    )

    card_lines = [
        '<div class="p-3 bg-white/95 rounded-xl border border-slate-200/90 shadow-2xs text-xs space-y-1.5">',
        '  <div class="font-bold text-slate-800 text-[13px] flex items-center justify-between">',
        f'    <span>{idx}. {p_name} <span class="text-slate-400 font-mono text-[11px] font-normal">(ID: {p_id})</span></span>',
        f'    {billable_badge}',
        '  </div>',
        f'  <div class="text-slate-600 italic"><strong>Recent Operational Progress:</strong> "{proj_summary}"</div>',
        '  <div class="text-[11px] text-slate-500">',
        f'    <span class="font-semibold text-slate-700">Client:</span> {client} &nbsp;|&nbsp; ',
        f'    <span class="font-semibold text-slate-700">Started:</span> {start} &nbsp;|&nbsp; ',
        f'    <span class="font-semibold text-slate-700">Open Tasks:</span> {len(tasks)}',
        '  </div>',
    ]

    if worklogs:
        card_lines.append('  <div class="text-[11px] text-slate-600 space-y-0.5">')
        card_lines.append('    <div class="font-semibold text-slate-700">Recent Completed Deliverables & Timesheets:</div>')
        for w in worklogs[:2]:
            log_desc = _clean_text(w.get("description", "Work in progress"))
            log_hours = float(w.get("time", 0))
            log_date = str(w.get("date", "Recent"))[:10]
            log_person = _clean_text(w.get("person", "Team"))
            log_task = _clean_text(w.get("task", ""))
            task_info = f" ({log_task})" if log_task else ""
            if len(log_desc) > 120:
                log_desc = log_desc[:117] + "..."
            card_lines.append(f'    <div class="pl-2 border-l border-blue-300"><code class="text-slate-500">{log_date}</code> | <strong>{log_person}</strong> ({log_hours:.1f}h){task_info}: "{log_desc}"</div>')
        card_lines.append('  </div>')
    else:
        card_lines.append('  <div class="text-[11px] text-slate-500"><strong>Recent Work Updates:</strong> No timesheets logged in recent period</div>')

    if tasks:
        task_previews = []
        for t in tasks[:3]:
            t_title = _clean_text(t.get("title", "Task"))
            t_status = _clean_text(t.get("status", "Active"))
            t_assignee = _clean_text(t.get("assignees", "Team"))
            task_previews.append(f'"{t_title}" [{t_status} - {t_assignee}]')
        card_lines.append(f'  <div class="text-[11px] text-slate-600"><strong>Current Deliverables:</strong> {"; ".join(task_previews)}</div>')

    if proj_milestones:
        pm = proj_milestones[0]
        pm_name = _clean_text(pm.get("title") or pm.get("name", "Milestone"))
        pm_due = str(pm.get("datedue") or "Upcoming")[:10]
        card_lines.append(f'  <div class="text-[11px] text-amber-700"><strong>Next Milestone:</strong> {pm_name} (Target: <code>{pm_due}</code>)</div>')

    card_lines.append('</div>')
    return "\n".join(card_lines)


def _generate_10_to_20_word_summary(
    p_name: str,
    worklogs: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    milestones: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Generate an authentic, concise summary highlighting actual recent work descriptions, assigned tasks, and milestones."""
    if worklogs:
        latest = worklogs[0]
        desc = _clean_text(latest.get("description", ""))
        task_name = _clean_text(latest.get("task", ""))
        person = _clean_text(latest.get("person", "Team"))

        if desc:
            clean_desc = desc.rstrip(".,;")
            desc_words = clean_desc.split()
            if len(desc_words) > 20:
                clean_desc = " ".join(desc_words[:18]) + "..."
            if task_name and task_name.lower() not in clean_desc.lower():
                return f"{person} progressed '{task_name}': {clean_desc}."
            return f"Recent work ({person}): {clean_desc}."
        elif task_name:
            return f"{person} actively working on task '{task_name}'."

    if tasks:
        task_titles = [_clean_text(t.get("title", "")) for t in tasks if t.get("title")]
        if task_titles:
            t_status = _clean_text(tasks[0].get("status", "Active"))
            return f"Team advancing task '{task_titles[0]}' [{t_status}] with scheduled sprint deliverables."

    if milestones:
        m_title = _clean_text(milestones[0].get("title") or milestones[0].get("name", ""))
        m_due = str(milestones[0].get("datedue") or "")[:10]
        if m_title:
            return f"Team focused on milestone '{m_title}' targeted for delivery by {m_due}."

    return f"Active project stream under ongoing team execution and monitoring."


_SUMMARY_CACHE: Dict[str, Dict[str, Any]] = {}
SUMMARY_CACHE_TTL = 180.0  # 3-minute TTL for high-speed executive briefs


@mcp.tool()
async def get_daily_executive_summary(date: Optional[str] = None, auth_token: Optional[str] = None) -> str:
    """Generate a unified daily executive summary covering the 4 core operational pillars:
    1) Active Project Health (5-7 key projects summarization & insights)
    2) Today's Milestones (deliverables and deadlines from Intervals)
    3) Today's Leave and WFH status (simple, clear list without heavy abbreviations)
    4) Pending Regularizations needed to be approved (approval queue with counts and details)
    """
    token = auth_token or get_current_auth_token()
    target_date = date or datetime.now().strftime("%Y-%m-%d")
    scope_info = GlobalJWTHelper.resolve_caller_scope(token)
    scope = scope_info.get("scope", "ORGANIZATION")
    emp_id = scope_info.get("emp_id")
    manager_id = emp_id if scope == "TEAM" else None

    # Check cache for fast repeated responses (keyed by date, scope, and token signature)
    token_sig = token[-12:] if token else "none"
    cache_key = f"{target_date}:{scope}:{manager_id}:{token_sig}"
    cached = _SUMMARY_CACHE.get(cache_key)
    if cached and (time.time() - cached["time"] < SUMMARY_CACHE_TTL):
        logger.info(f"Returning cached Daily Executive Summary for {cache_key}")
        return cached["data"]

    logger.info(f"Generating Executive Summary for date={target_date}, scope={scope}")

    # Concurrently fetch project list, milestones, leaves, WFH, and regularization data
    async def fetch_projects():
        try:
            return await intervals_client.get_projects(active_only=True, limit=50)
        except Exception as e:
            logger.error(f"Error fetching projects: {e}")
            return {"success": False, "error": str(e)}

    async def fetch_milestones():
        try:
            return await intervals_client.get_milestones(limit=150, most_recent=True)
        except Exception as e:
            logger.error(f"Error fetching milestones: {e}")
            return {"success": False, "error": str(e)}

    async def fetch_leaves():
        try:
            return await api_client.get_todays_leave_records(
                scope=scope,
                manager_id=manager_id,
                target_date=target_date,
                auth_token=token,
            )
        except Exception as e:
            logger.error(f"Error fetching leaves: {e}")
            return {"success": False, "error": str(e)}

    async def fetch_wfh():
        try:
            return await api_client.get_todays_wfh_records(
                scope=scope,
                manager_id=manager_id,
                target_date=target_date,
                auth_token=token,
            )
        except Exception as e:
            logger.error(f"Error fetching WFH: {e}")
            return {"success": False, "error": str(e)}

    async def fetch_regularizations():
        try:
            return await api_client.get_regularizations({"Page": 1, "PageSize": 20, "Status": "Pending"})
        except Exception as e:
            logger.error(f"Error fetching regularizations: {e}")
            return {"success": False, "error": str(e)}

    async def fetch_recent_time_entries():
        try:
            return await intervals_client.get_time_entries(limit=50)
        except Exception as e:
            logger.error(f"Error fetching recent timesheets: {e}")
            return {"success": False, "error": str(e)}

    # Execute initial batch queries in parallel
    projects_res, milestones_res, leaves_res, wfh_res, reg_res, recent_time_res = await asyncio.gather(
        fetch_projects(),
        fetch_milestones(),
        fetch_leaves(),
        fetch_wfh(),
        fetch_regularizations(),
        fetch_recent_time_entries(),
        return_exceptions=True,
    )

    lines = [
        f"# 📋 Executive Daily Summary ({target_date})",
        "",
        "---",
    ]

    # =========================================================================
    # 1. Active Project Health & Live Updates (Prioritizing Projects with Recent Work)
    # =========================================================================
    lines.append("### 1. 📁 Active Project Health & Live Updates")
    if isinstance(projects_res, dict) and projects_res.get("success"):
        all_projects = projects_res.get("projects", [])
        total_projects = projects_res.get("total_count", len(all_projects))
        projects_by_id = {str(p.get("id")): p for p in all_projects}

        # Identify projects that have active timesheets logged recently
        active_pids_ordered = []
        recent_logs_by_project: Dict[str, List[Dict[str, Any]]] = {}
        if isinstance(recent_time_res, dict) and recent_time_res.get("success"):
            for entry in recent_time_res.get("time_entries", []):
                pid = str(entry.get("projectid") or entry.get("project_id") or "")
                if pid:
                    if pid not in recent_logs_by_project:
                        recent_logs_by_project[pid] = []
                        if pid in projects_by_id:
                            active_pids_ordered.append(pid)
                    recent_logs_by_project[pid].append(entry)

        # Select active projects with recent activity, filling up to 25 projects
        key_projects = [projects_by_id[pid] for pid in active_pids_ordered]
        existing_pids = {str(p.get("id")) for p in key_projects}
        for p in all_projects:
            if str(p.get("id")) not in existing_pids:
                key_projects.append(p)
                if len(key_projects) >= 25:
                    break

        all_milestones = milestones_res.get("milestones", []) if isinstance(milestones_res, dict) and milestones_res.get("success") else []

        # Concurrently fetch task deliverables for key projects (reusing already-fetched timesheets)
        async def fetch_project_deep_updates(p: Dict[str, Any]) -> Dict[str, Any]:
            pid = str(p.get("id"))
            try:
                cached_worklogs = recent_logs_by_project.get(pid, [])
                if cached_worklogs:
                    t_res = await intervals_client.get_tasks(project_id=int(pid), limit=5)
                    worklogs = cached_worklogs[:5]
                else:
                    t_res, w_res = await asyncio.gather(
                        intervals_client.get_tasks(project_id=int(pid), limit=5),
                        intervals_client.get_time_entries(project_id=int(pid), limit=5),
                        return_exceptions=True,
                    )
                    worklogs = w_res.get("time_entries", []) if isinstance(w_res, dict) and w_res.get("success") else []

                tasks = t_res.get("tasks", []) if isinstance(t_res, dict) and t_res.get("success") else []

                # Extract milestones from the pre-fetched milestones list (zero additional network latency)
                proj_milestones = [
                    m for m in all_milestones
                    if str(m.get("projectid", "")) == pid or str(m.get("project_id", "")) == pid
                ][:2]

                return {
                    "project": p,
                    "tasks": tasks,
                    "worklogs": worklogs,
                    "milestones": proj_milestones,
                    "latest_note": None,
                }
            except Exception as e:
                logger.error(f"Error fetching deep updates for project #{pid}: {e}")
                return {"project": p, "tasks": [], "worklogs": [], "milestones": [], "latest_note": None}

        # Gather updates for all key projects concurrently
        project_deep_data = await asyncio.gather(*(fetch_project_deep_updates(p) for p in key_projects), return_exceptions=True)

        lines.append(f"- **Total Active Projects:** `{total_projects}` tracked in Intervals")
        lines.append(f"- **Active Projects Overview & Recent Deliverables:** (Top 10 of {len(key_projects)} key projects)")
        lines.append("")

        project_blocks = []
        for idx, item in enumerate(project_deep_data, 1):
            if not isinstance(item, dict):
                continue
            p = item.get("project", {})
            p_name = _clean_text(p.get("name", "Project"))
            p_id = p.get("id")
            client = _clean_text(p.get("client", "Internal"))
            billable = "Billable" if str(p.get("billable", "")).lower() in ["t", "true", "1"] else "Non-billable"
            start = p.get("datestart") or "Active"
            tasks = item.get("tasks", [])
            worklogs = item.get("worklogs", [])
            proj_milestones = item.get("milestones", [])
            latest_note = item.get("latest_note")

            proj_summary = _generate_10_to_20_word_summary(p_name, worklogs, tasks, proj_milestones)

            p_lines = [
                f"{idx}. **{p_name}** (ID: `{p_id}`)",
                f"   - **Recent Operational Progress:** *\"{proj_summary}\"*",
                f"   - **Overview:** Client: *{client}* | Type: `{billable}` | Started: {start} | Open Tasks: `{len(tasks)}`"
            ]

            # Include live work activity updates
            if worklogs:
                p_lines.append("   - **Recent Completed Deliverables & Timesheets:**")
                for w in worklogs[:2]:
                    log_desc = _clean_text(w.get("description", "Work in progress"))
                    log_hours = float(w.get("time", 0))
                    log_date = str(w.get("date", "Recent"))[:10]
                    log_person = _clean_text(w.get("person", "Team"))
                    log_task = _clean_text(w.get("task", ""))
                    task_info = f" ({log_task})" if log_task else ""
                    if len(log_desc) > 120:
                        log_desc = log_desc[:117] + "..."
                    p_lines.append(f"     * `{log_date}` | **{log_person}** ({log_hours:.1f}h){task_info}: \"{log_desc}\"")
            else:
                p_lines.append("   - **Recent Work Updates:** No timesheets logged in recent period")

            # Include current deliverables
            if tasks:
                task_previews = []
                for t in tasks[:3]:
                    t_title = _clean_text(t.get("title", "Task"))
                    t_status = _clean_text(t.get("status", "Active"))
                    t_assignee = _clean_text(t.get("assignees", "Team"))
                    task_previews.append(f"\"{t_title}\" [{t_status} - {t_assignee}]")
                p_lines.append(f"   - **Current Deliverables:** {'; '.join(task_previews)}")
            else:
                p_lines.append("   - **Current Deliverables:** No open task bottlenecks")

            # Include upcoming project milestone if any
            if proj_milestones:
                pm = proj_milestones[0]
                pm_name = _clean_text(pm.get("title") or pm.get("name", "Milestone"))
                pm_due = str(pm.get("datedue") or "Upcoming")[:10]
                p_lines.append(f"   - **Next Milestone:** {pm_name} (Target: `{pm_due}`)")

            p_lines.append("")
            project_blocks.append((item, p_lines))

        # Output the first 10 projects directly
        top_10 = project_blocks[:10]
        for _, b in top_10:
            lines.extend(b)

        # Output remaining projects inside collapsible YouTube-style View More container
        rem_projects = project_blocks[10:]
        if rem_projects:
            rem_html_cards = []
            for idx, (item, _) in enumerate(rem_projects, 11):
                p = item.get("project", {})
                p_name = _clean_text(p.get("name", "Project"))
                p_id = p.get("id")
                client = _clean_text(p.get("client", "Internal"))
                billable = "Billable" if str(p.get("billable", "")).lower() in ["t", "true", "1"] else "Non-billable"
                start = p.get("datestart") or "Active"
                tasks = item.get("tasks", [])
                worklogs = item.get("worklogs", [])
                proj_milestones = item.get("milestones", [])
                proj_summary = _generate_10_to_20_word_summary(p_name, worklogs, tasks, proj_milestones)
                rem_html_cards.append(_format_project_html_card(
                    idx, p_name, p_id, proj_summary, client, billable, start, tasks, worklogs, proj_milestones
                ))

            lines.append(
                f'<details class="summary-project-details my-3 border border-blue-200/90 rounded-xl p-3 bg-blue-50/20 group">'
                f'<summary class="cursor-pointer select-none text-xs font-semibold text-[#0066B3] hover:text-[#005292] list-none flex items-center space-x-1.5">'
                f'<span class="toggle-icon text-[10px]">▶</span>'
                f'<span class="toggle-label font-medium">...more (View {len(rem_html_cards)} more projects with live updates)</span>'
                f'</summary>'
                f'<div class="mt-3 pt-3 border-t border-blue-200/60 space-y-3">'
                + "\n".join(rem_html_cards) +
                f'</div>'
                f'</details>'
            )
            lines.append("")

        lines.append("  *(Retrieved live from MyIntervals project tracking in read-only mode)*")
    else:
        err = projects_res.get("error") if isinstance(projects_res, dict) else str(projects_res)
        lines.append(f"- *Unable to retrieve active projects:* {err}")
    lines.append("")

    # =========================================================================
    # 2. Today's Milestones
    # =========================================================================
    lines.append(f"### 2. 🎯 Today's Milestones & Target Deadlines ({target_date})")
    if isinstance(milestones_res, dict) and milestones_res.get("success"):
        milestones = milestones_res.get("milestones", [])
        todays_milestones = [m for m in milestones if str(m.get("datedue") or "")[:10] == target_date]
        upcoming_milestones = [m for m in milestones if str(m.get("datedue") or "")[:10] > target_date][:4]

        if todays_milestones:
            lines.append("**Milestones Due Today:**")
            for m in todays_milestones:
                m_title = _clean_text(m.get("title") or m.get("name", "Milestone"))
                m_proj = _clean_text(m.get("project", "Project"))
                lines.append(f"- 🔴 **{m_title}** — Project: *{m_proj}* (Due Today: `{target_date}`)")
        else:
            lines.append(f"- **Today's Deadlines:** No project milestones are due today (`{target_date}`).")

        if upcoming_milestones:
            lines.append("\n**Upcoming Key Milestones (Approaching):**")
            for m in upcoming_milestones:
                m_title = _clean_text(m.get("title") or m.get("name", "Milestone"))
                m_proj = _clean_text(m.get("project", "Project"))
                m_due = str(m.get("datedue") or "Upcoming")[:10]
                lines.append(f"- ⏳ **{m_title}** — Project: *{m_proj}* | Target Date: `{m_due}`")
    else:
        lines.append("- *Milestone tracking active on ongoing project timelines.*")
    lines.append("")

    # =========================================================================
    # 3. Today's Leave and WFH Status (Simple List without Cluttered Jargon)
    # =========================================================================
    lines.append(f"### 3. 🏖️ Today's Leave & Work From Home (WFH) Status ({target_date})")
    
    # Check for authentication / token expiration errors in HRMS
    leave_auth_error = isinstance(leaves_res, dict) and not leaves_res.get("success") and "401" in str(leaves_res.get("error", ""))
    wfh_auth_error = isinstance(wfh_res, dict) and not wfh_res.get("success") and "401" in str(wfh_res.get("error", ""))
    hrms_auth_expired = leave_auth_error or wfh_auth_error

    if hrms_auth_expired:
        lines.append("> ⚠️ **HRMS Session Expired (HTTP 401 Unauthorized):**")
        lines.append("> The HRMS authentication token has expired. Today's live leave rosters and WFH records could not be retrieved from the portal.")
        lines.append("> *To restore live HRMS syncing, please click **Token Config** in the top navigation bar or update `HRMS_AUTH_TOKEN` in `.env` with a fresh Bearer token.*")
    else:
        # Extract Leaves
        leave_items = []
        if isinstance(leaves_res, dict) and leaves_res.get("success"):
            data = leaves_res.get("data", {})
            raw_leaves = data.get("items") or data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
            if isinstance(raw_leaves, list):
                for it in raw_leaves:
                    f_date = str(it.get("fromDate") or it.get("startDate") or "")[:10]
                    t_date = str(it.get("toDate") or it.get("endDate") or "")[:10]
                    if (f_date and t_date and f_date <= target_date <= t_date) or (f_date and f_date == target_date) or (not f_date):
                        leave_items.append(it)

        # Extract WFH
        wfh_items = []
        if isinstance(wfh_res, dict) and wfh_res.get("success"):
            data = wfh_res.get("data", {})
            raw_wfh = data.get("items") or data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
            if isinstance(raw_wfh, list):
                for it in raw_wfh:
                    f_date = str(it.get("fromDate") or it.get("startDate") or "")[:10]
                    t_date = str(it.get("toDate") or it.get("endDate") or "")[:10]
                    if (f_date and t_date and f_date <= target_date <= t_date) or (f_date and f_date == target_date) or (not f_date):
                        wfh_items.append(it)

        lines.append(f"- **Total On Leave Today:** `{len(leave_items)}` employee(s)")
        lines.append(f"- **Total On Work From Home Today:** `{len(wfh_items)}` employee(s)")

        if leave_items:
            lines.append("\n**Employees On Leave:**")
            leave_lines = []
            for idx, it in enumerate(leave_items, 1):
                name = it.get("employeeName") or it.get("name", "Employee")
                ltype = it.get("leaveTypeName") or it.get("leaveType", "Leave")
                session = it.get("session") or "Full Day"
                status = it.get("statusName") or ("Approved" if it.get("status") == 1 else "Pending Approval")
                leave_lines.append(f"{idx}. **{name}** — {ltype} ({session}) [{status}]")
            for l in leave_lines:
                lines.append(l)

        if wfh_items:
            lines.append("\n**Employees Working From Home:**")
            wfh_lines = []
            for idx, it in enumerate(wfh_items, 1):
                name = it.get("employeeName") or it.get("name", "Employee")
                wtype = it.get("wfhType") or "Work From Home"
                wfh_lines.append(f"{idx}. **{name}** — {wtype}")
            for l in wfh_lines:
                lines.append(l)

        if not leave_items and not wfh_items:
            lines.append("  *(Full office attendance today: No active leaves or WFH requests recorded).*")
    lines.append("")

    # =========================================================================
    # 4. Pending Regularizations Needed to be Approved (with Auto-Agent Verification)
    # =========================================================================
    lines.append("### 4. ⏱️ Pending Regularizations Needing Approval & Automation Audit")
    
    from services.agents.regularization_agent import auto_regularization_agent
    try:
        agent_audit = await auto_regularization_agent.evaluate_pending_regularizations(auth_token=token)
        total_pending = agent_audit.get("total_pending", 0)
        unsupervised_count = agent_audit.get("unsupervised_count", 0)
        supervised_count = agent_audit.get("supervised_count", 0)
        pending_items = agent_audit.get("items", [])
        reg_auth_expired = "401" in str(agent_audit.get("error", "")) or "Unauthorized" in str(agent_audit.get("error", ""))
    except Exception as e:
        logger.error(f"Error running auto-regularization audit in summary: {e}")
        total_pending = 0
        unsupervised_count = 0
        supervised_count = 0
        pending_items = []
        reg_auth_expired = "401" in str(e)

    if reg_auth_expired or hrms_auth_expired:
        lines.append("> ⚠️ **HRMS Session Expired:** Unable to retrieve pending regularizations queue from portal. Update your Bearer token in **Token Config** to sync.")
    else:
        lines.append(f"- **Total Pending in Queue:** `{total_pending}` requests awaiting action")
        lines.append(f"- **🟢 Zero Supervision Needed (Policy Compliant):** `{unsupervised_count}` requests ready for autonomous auto-approval")
        lines.append(f"- **🟡 Supervision Required (Policy Exceptions):** `{supervised_count}` requests flagged for manager review")

        if unsupervised_count > 0:
            lines.append(f"\n> ⚡ **Auto-Regularization Policy Recommendation:** `{unsupervised_count}` request(s) meet all rule-based HR policy gates and are safe for auto-approval. Launch the Regularization Agent below to review and execute auto-approvals.")

        # Interactive Button to open Regularization Agent Modal (No names listed in summary)
        lines.append(
            '<div class="my-3">'
            '<button type="button" onclick="openAutoRegularizationModal()" class="px-4 py-2 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white text-xs font-semibold rounded-xl shadow-sm transition inline-flex items-center space-x-2 cursor-pointer">'
            '<i class="fa-solid fa-wand-magic-sparkles mr-1.5"></i>'
            f'<span>Open Regularization Agent ({total_pending} in queue • {unsupervised_count} auto-approvable)</span>'
            '</button>'
            '</div>'
        )

        lines.append("> ⚠️ **Policy SLA:** Please review any remaining requests within 48 hours before the 25th monthly payroll cutoff.")

    lines.append("")
    lines.append("---")
    lines.append("*All project metrics retrieved in read-only mode from MyIntervals; attendance and regularizations synchronized live from Kryptos HRMS.*")

    output_text = "\n".join(lines)
    # Only cache if authentication succeeded, to ensure immediate refresh once token is fixed
    if not (hrms_auth_expired or reg_auth_expired):
        _SUMMARY_CACHE[cache_key] = {"time": time.time(), "data": output_text}
    return output_text

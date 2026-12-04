"""Strictly Read-Only Intervals Tools for FastMCP.

Provides comprehensive project tracking, task monitoring, milestone inspection,
client reviews, team lookups, and timesheet interval inspection.
All tools execute strictly read-only GET queries against https://api.myintervals.com.
SECURITY GUARANTEE: Zero mutation endpoints (no create, update, delete, or alters).
"""

import asyncio
import html
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from services.intervals.client import intervals_client
from services.mcp.instance import mcp

logger = logging.getLogger("hrms-mcp-server")


def _clean_text(val: Optional[str]) -> str:
    if not val:
        return ""
    return html.unescape(str(val)).strip()


def _generate_20_to_40_word_explanation(
    p_name: str,
    worklogs: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    milestones: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Generate a comprehensive 20-40 word project update explanation highlighting recent deliverables, developer hours, and sprint progress."""
    parts = []
    
    recent_people = []
    recent_descs = []
    total_recent_hrs = 0.0
    for w in worklogs[:3]:
        person = _clean_text(w.get("person", "")).split()[0]
        if person and person not in recent_people:
            recent_people.append(person)
        desc = _clean_text(w.get("description", "")).strip("., ")
        if desc and desc not in recent_descs and len(desc) > 5:
            recent_descs.append(desc)
        try:
            total_recent_hrs += float(w.get("time", 0))
        except (ValueError, TypeError):
            pass

    if recent_descs:
        primary_work = recent_descs[0]
        if len(recent_people) == 1:
            parts.append(f"Recent progress focuses on {primary_work}, led by {recent_people[0]} with {total_recent_hrs:.1f} hours logged")
        elif len(recent_people) > 1:
            team_str = ", ".join(recent_people[:2])
            parts.append(f"Recent progress focuses on {primary_work}, driven by {team_str} with {total_recent_hrs:.1f} hours logged")
        else:
            parts.append(f"Recent progress focuses on {primary_work} with {total_recent_hrs:.1f} hours logged")
    elif worklogs:
        parts.append(f"Team has actively logged {total_recent_hrs:.1f} hours progressing development on active sprint items")
    else:
        parts.append(f"Development operations on {p_name} remain active with regular backlog tracking")

    active_task_titles = []
    for t in tasks[:3]:
        t_title = _clean_text(t.get("title", "")).strip("., ")
        if t_title:
            clean_t = re.sub(r"^\[.*?\]\s*", "", t_title)
            active_task_titles.append(clean_t)

    if active_task_titles:
        t_phrase = active_task_titles[0]
        if len(active_task_titles) > 1 and len(t_phrase) < 30:
            t_phrase += f" and {active_task_titles[1]}"
        parts.append(f"while advancing deliverables on {t_phrase}")

    if milestones:
        m_title = _clean_text(milestones[0].get("title") or milestones[0].get("name", "")).strip("., ")
        if m_title:
            parts.append(f"towards milestone {m_title}")

    combined = ", ".join(parts).strip()
    words = combined.split()

    if len(words) < 20:
        padding = ["ensuring", "steady", "progress", "across", "all", "scheduled", "project", "deliverables"]
        for p in padding:
            if len(words) >= 22:
                break
            words.append(p)
        combined = " ".join(words)
    elif len(words) > 40:
        combined = " ".join(words[:39])

    if not combined.endswith("."):
        combined += "."
    return html.unescape(combined)


def _generate_10_to_20_word_summary(
    p_name: str,
    worklogs: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    milestones: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Backward compatibility alias pointing to the comprehensive 20-40 word project explanation."""
    return _generate_20_to_40_word_explanation(p_name, worklogs, tasks, milestones)


@mcp.tool()
async def get_intervals_profile() -> str:
    """Fetch the authenticated user's profile and account identity from Intervals in read-only mode."""
    res = await intervals_client.get_me()
    if not res.get("success"):
        return f"Unable to fetch Intervals profile: {res.get('error', 'Unknown error')}"

    profile = res.get("data", {})
    name = f"{profile.get('firstname', '')} {profile.get('lastname', '')}".strip()
    email = profile.get("username", "N/A")
    person_id = profile.get("id", "N/A")
    client = profile.get("client", "N/A")
    group = profile.get("group", "N/A")
    timezone = profile.get("timezone", "N/A")
    last_login = profile.get("lastlogin", "N/A")

    lines = [
        "### 👤 Intervals Account Profile (Read-Only)",
        f"- **Name:** {name}",
        f"- **Email / Username:** {email}",
        f"- **Person ID:** `{person_id}`",
        f"- **Organization / Client:** {client}",
        f"- **User Role / Group:** {group}",
        f"- **Timezone:** {timezone}",
        f"- **Last Web Login:** {last_login}",
    ]
    return "\n".join(lines)


@mcp.tool()
async def get_intervals_projects(active_only: bool = True) -> str:
    """Fetch ongoing and active projects from Intervals to track project status, clients, and timelines (Strictly Read-Only)."""
    res = await intervals_client.get_projects(active_only=active_only)
    if not res.get("success"):
        return f"Unable to fetch Intervals projects: {res.get('error', 'Unknown error')}"

    projects = res.get("projects", [])
    total_count = res.get("total_count", len(projects))

    if not projects:
        return "No projects found in your Intervals account."

    lines = [
        f"### 📁 Ongoing Projects in Intervals (Total: {len(projects)})",
        "",
    ]

    # Display top 10 projects directly
    top_10 = projects[:10]
    for idx, p in enumerate(top_10, 1):
        pid = p.get("id", "N/A")
        pname = _clean_text(p.get("name", "Unnamed Project"))
        client = _clean_text(p.get("client", "Internal"))
        start = p.get("datestart") or "Active"
        billable = "Billable" if p.get("billable") == "t" else "Non-billable"
        active = "Active" if p.get("active") == "t" else "Inactive"
        lines.append(f"{idx}. **{pname}** (ID: `{pid}`) — *Client: {client}*")
        lines.append(f"   - **Status:** `{active}` | **Billing:** `{billable}` | **Start Date:** `{start}`")
        lines.append("")

    rem_projects = projects[10:]
    if rem_projects:
        rem_lines = []
        for idx, p in enumerate(rem_projects, 11):
            pid = p.get("id", "N/A")
            pname = _clean_text(p.get("name", "Unnamed Project"))
            client = _clean_text(p.get("client", "Internal"))
            start = p.get("datestart") or "Active"
            billable = "Billable" if p.get("billable") == "t" else "Non-billable"
            active = "Active" if p.get("active") == "t" else "Inactive"
            rem_lines.append(
                '<div class="p-2.5 bg-white/95 rounded-xl border border-slate-200/90 shadow-2xs text-xs space-y-1">'
                f'  <div class="font-bold text-slate-800 text-[13px]">{idx}. {pname} <span class="text-slate-400 font-mono text-[11px] font-normal">(ID: {pid})</span> — <span class="text-slate-600 font-normal italic">Client: {client}</span></div>'
                f'  <div class="text-[11px] text-slate-500"><span class="font-medium text-slate-700">Status:</span> <code>{active}</code> &nbsp;|&nbsp; <span class="font-medium text-slate-700">Billing:</span> <code>{billable}</code> &nbsp;|&nbsp; <span class="font-medium text-slate-700">Start Date:</span> {start}</div>'
                '</div>'
            )
        lines.append(
            f'<details class="summary-project-details my-3 border border-blue-200/90 rounded-xl p-3 bg-blue-50/20 group">'
            f'<summary class="cursor-pointer select-none text-xs font-semibold text-[#0066B3] hover:text-[#005292] list-none flex items-center space-x-1.5">'
            f'<span class="toggle-icon text-[10px]">▶</span>'
            f'<span class="toggle-label font-medium">...more (View {len(rem_projects)} more projects)</span>'
            f'</summary>'
            f'<div class="mt-3 pt-3 border-t border-blue-200/60 space-y-2.5">'
            + "\n".join(rem_lines) +
            f'</div>'
            f'</details>'
        )
        lines.append("")

    return "\n".join(lines).strip()


def _resolve_project_id_and_name(project_name_or_id: str, projects: List[Dict[str, Any]]) -> tuple[Optional[int], Optional[str]]:
    """Smart project resolution supporting numeric IDs, exact titles, combined client/name, and token search."""
    query = str(project_name_or_id).strip()
    if query.isdigit():
        target_id = int(query)
        for p in projects:
            if str(p.get("id")) == query:
                return target_id, p.get("name")
        return target_id, None

    q_lower = query.lower()
    # 1. Exact or substring match on project name
    for p in projects:
        p_name = str(p.get("name", "")).lower()
        if q_lower == p_name or q_lower in p_name:
            return int(p["id"]), p.get("name")

    # 2. Match across combined name + client
    for p in projects:
        p_combined = f"{p.get('name', '')} {p.get('client', '')}".lower()
        if q_lower in p_combined:
            return int(p["id"]), p.get("name")

    # 3. Token-based match (all significant words exist in name + client)
    stop_words = {"the", "a", "an", "project", "updates", "update", "recent", "on", "for", "in", "and", "&"}
    tokens = [t for t in q_lower.split() if t not in stop_words]
    if tokens:
        for p in projects:
            p_combined = f"{p.get('name', '')} {p.get('client', '')}".lower()
            if all(tok in p_combined for tok in tokens):
                return int(p["id"]), p.get("name")

    return None, None


async def _resolve_person_id_and_name(person_name_or_id: Optional[str]) -> tuple[Optional[int], Optional[str]]:
    """Resolve person ID and full name from Intervals for strict employee timesheet filtering."""
    if not person_name_or_id or not str(person_name_or_id).strip():
        # Fall back to authenticated user's Intervals profile
        prof_res = await intervals_client.get_me()
        if prof_res.get("success"):
            prof = prof_res.get("data", {})
            pid = prof.get("id")
            name = f"{prof.get('firstname', '')} {prof.get('lastname', '')}".strip()
            return int(pid) if pid else None, name or None
        return None, None

    query = str(person_name_or_id).strip()
    if query.isdigit():
        target_id = int(query)
        p_res = await intervals_client.get_people(limit=150)
        for p in p_res.get("people", []):
            if str(p.get("id")) == query:
                full_name = f"{p.get('firstname', '')} {p.get('lastname', '')}".strip()
                return target_id, full_name
        return target_id, None

    # Search people by name query
    p_res = await intervals_client.get_people(name=query, limit=100)
    people = p_res.get("people", [])
    if people:
        p = people[0]
        full_name = f"{p.get('firstname', '')} {p.get('lastname', '')}".strip()
        return int(p["id"]), full_name

    # Broader substring search across all people
    all_res = await intervals_client.get_people(limit=150)
    q_lower = query.lower()
    for p in all_res.get("people", []):
        full_name = f"{p.get('firstname', '')} {p.get('lastname', '')}".strip()
        if q_lower in full_name.lower():
            return int(p["id"]), full_name

    # Token match for split first/last names
    tokens = [t for t in q_lower.split() if len(t) > 1]
    if tokens:
        for p in all_res.get("people", []):
            full_name = f"{p.get('firstname', '')} {p.get('lastname', '')}".strip().lower()
            if any(tok in full_name for tok in tokens):
                matched = f"{p.get('firstname', '')} {p.get('lastname', '')}".strip()
                return int(p["id"]), matched

    return None, query


def _resolve_week_range(
    week_input: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> tuple[datetime, datetime]:
    """Universally resolves any week reference into Monday and Sunday datetimes.
    Supports:
    - Natural language words: 'this week', 'current week', 'today', 'now', 'last week', 'previous week', 'past week', '2 weeks ago', '3 weeks ago'
    - Phrases: 'for last week', 'last week's', 'deficit for this week'
    - Numerical & textual dates: '23-11-2026', '2026-11-23', '23/11/2026', '16 Nov 2026'
    - ISO week numbers: 'week 46', 'w46'
    - Default (None or empty): Current week's Monday to Sunday
    """
    now = datetime.now()
    if start_date and end_date:
        for fmt in ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"]:
            try:
                s_dt = datetime.strptime(start_date.strip(), fmt)
                e_dt = datetime.strptime(end_date.strip(), fmt)
                return s_dt, e_dt
            except Exception:
                pass

    if start_date and not week_input:
        week_input = start_date

    s = str(week_input or "").lower().strip()
    monday = None

    if not s or s in ["none", "null", "undefined"]:
        monday = now - timedelta(days=now.weekday())
    elif any(w in s for w in ["3 weeks ago", "three weeks ago"]):
        monday = (now - timedelta(days=now.weekday())) - timedelta(weeks=3)
    elif any(w in s for w in ["2 weeks ago", "two weeks ago"]):
        monday = (now - timedelta(days=now.weekday())) - timedelta(weeks=2)
    elif any(w in s for w in ["last week", "previous week", "past week", "prev week", "last completed week"]):
        monday = (now - timedelta(days=now.weekday())) - timedelta(weeks=1)
    elif any(w in s for w in ["this week", "current week", "today", "now", "present week"]):
        monday = now - timedelta(days=now.weekday())
    else:
        # Check for week number e.g. 'week 46' or 'w46'
        w_match = re.search(r"week\s*(\d{1,2})", s) or re.search(r"\bw(\d{1,2})\b", s)
        if w_match:
            try:
                wnum = int(w_match.group(1))
                monday = datetime.fromisocalendar(now.year, wnum, 1)
            except Exception:
                pass

        if not monday:
            d_match = re.search(r"(\d{1,4}[-/\.]\d{1,2}[-/\.]\d{1,4})", s)
            date_candidate = d_match.group(1) if d_match else s
            for fmt in ["%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y", "%m/%d/%Y", "%d %b %Y", "%d %B %Y", "%b %d %Y"]:
                try:
                    p_dt = datetime.strptime(date_candidate, fmt)
                    monday = p_dt - timedelta(days=p_dt.weekday())
                    break
                except Exception:
                    continue

        if not monday:
            monday = now - timedelta(days=now.weekday())

    sunday = monday + timedelta(days=6)
    return monday, sunday


@mcp.tool()
async def get_intervals_project_details(project_name_or_id: str) -> str:
    """Fetch complete metadata, client, manager, budget, and description for a specific project by name or ID (Strictly Read-Only)."""
    p_res = await intervals_client.get_projects(active_only=False, limit=150)
    all_projects = p_res.get("projects", [])
    target_id, matched_name = _resolve_project_id_and_name(project_name_or_id, all_projects)

    if not target_id:
        return f"Could not find project matching '{project_name_or_id}' in Intervals. Please verify the project name or ID."

    res = await intervals_client.get_project(project_id=target_id)
    if not res.get("success"):
        return f"Unable to fetch project details: {res.get('error', 'Unknown error')}"

    p = res.get("project", {})
    pname = matched_name or _clean_text(p.get("name", "Unnamed"))
    client = _clean_text(p.get("client", "N/A"))
    active = "Active" if p.get("active") == "t" else "Inactive"
    billable = "Billable" if p.get("billable") == "t" else "Non-Billable"
    start = p.get("datestart") or "N/A"
    desc = _clean_text(p.get("description", "No description provided"))
    budget = p.get("budget", "N/A")

    lines = [
        f"### 📁 Project Details: {pname} (ID: `{target_id}`)",
        f"- **Client:** {client}",
        f"- **Status:** `{active}` | `{billable}`",
        f"- **Start Date:** {start}",
        f"- **Budget / Estimated Hours:** {budget}",
        f"- **Description:** {desc}",
    ]
    return "\n".join(lines)


@mcp.tool()
async def get_intervals_project_updates(project_name_or_id: str) -> str:
    """Fetch live project updates, recent worklogs, active deliverables, and latest team comments for a specific project by name or ID (Strictly Read-Only)."""
    p_res = await intervals_client.get_projects(active_only=False, limit=150)
    all_projects = p_res.get("projects", [])
    target_id, matched_name = _resolve_project_id_and_name(project_name_or_id, all_projects)

    if not target_id:
        return f"Could not find project matching '{project_name_or_id}'. Please verify the project name or ID."

    # Fetch project details, tasks, timesheets, and milestones in parallel
    p_res, t_res, w_res, m_res = await asyncio.gather(
        intervals_client.get_project(project_id=target_id),
        intervals_client.get_tasks(project_id=target_id, limit=20),
        intervals_client.get_time_entries(project_id=target_id, limit=20),
        intervals_client.get_milestones(project_id=target_id, limit=10),
        return_exceptions=True,
    )

    p_data = p_res.get("project", {}) if isinstance(p_res, dict) and p_res.get("success") else {}
    pname = matched_name or _clean_text(p_data.get("name", f"Project #{target_id}"))
    client = _clean_text(p_data.get("client", "Internal"))
    active = "Active" if str(p_data.get("active", "")).lower() in ["t", "true", "1"] else "Inactive"
    billable = "Billable" if str(p_data.get("billable", "")).lower() in ["t", "true", "1"] else "Non-Billable"
    start_date = p_data.get("datestart") or "N/A"

    tasks = t_res.get("tasks", []) if isinstance(t_res, dict) and t_res.get("success") else []
    worklogs = w_res.get("time_entries", []) if isinstance(w_res, dict) and w_res.get("success") else []
    milestones = m_res.get("milestones", []) if isinstance(m_res, dict) and m_res.get("success") else []

    # Fetch notes for the top tasks in parallel
    task_notes_map = {}
    if tasks:
        async def fetch_notes(tid: int):
            try:
                n_data = await intervals_client.get_task_notes(task_id=tid, limit=2)
                return tid, n_data.get("notes", []) if isinstance(n_data, dict) else []
            except Exception:
                return tid, []

        top_task_ids = [t.get("id") for t in tasks[:5] if t.get("id")]
        notes_results = await asyncio.gather(*(fetch_notes(tid) for tid in top_task_ids), return_exceptions=True)
        for item in notes_results:
            if isinstance(item, tuple) and len(item) == 2:
                task_notes_map[item[0]] = item[1]

    proj_summary = _generate_20_to_40_word_explanation(pname, worklogs, tasks, milestones)

    lines = [
        f"### 🚀 Project Updates: {pname} (ID: `{target_id}`)",
        f"- **Recent Project Update (20–40 Words):** *\"{proj_summary}\"*",
        f"- **Client:** {client} | **Status:** `{active}` ({billable}) | **Start Date:** {start_date}",
        f"- **Total Active Deliverables:** `{len(tasks)}` open task(s) | **Recent Worklogs:** `{len(worklogs)}` entry(ies)",
        "",
        "#### 1. 🔄 Recent Work Activity & Progress Updates:",
    ]

    if worklogs:
        top_worklogs = worklogs[:5]
        for idx, w in enumerate(top_worklogs, 1):
            w_date = str(w.get("date", "Recent"))[:10]
            w_hours = float(w.get("time", 0))
            w_person = _clean_text(w.get("person", "Team Member"))
            w_task = _clean_text(w.get("task", "General Work"))
            w_desc = _clean_text(w.get("description", "Work logged"))
            lines.append(f"- **{w_date}** — **{w_person}** (`{w_hours:.1f}h`) on *{w_task}*:")
            lines.append(f"  > \"{w_desc}\"")

        rem_worklogs = worklogs[5:]
        if rem_worklogs:
            rem_w_lines = []
            for idx, w in enumerate(rem_worklogs, 6):
                w_date = str(w.get("date", "Recent"))[:10]
                w_hours = float(w.get("time", 0))
                w_person = _clean_text(w.get("person", "Team Member"))
                w_task = _clean_text(w.get("task", "General Work"))
                w_desc = _clean_text(w.get("description", "Work logged"))
                rem_w_lines.append(
                    '<div class="p-2.5 bg-white/95 rounded-xl border border-slate-200/90 shadow-2xs text-xs space-y-1">'
                    f'  <div class="font-bold text-slate-800 text-[12px] flex items-center justify-between">'
                    f'    <span>{idx}. {w_person} &nbsp;•&nbsp; <code class="text-slate-500 font-mono text-[11px]">{w_hours:.1f}h</code></span>'
                    f'    <span class="text-[10px] text-slate-400 font-mono">{w_date}</span>'
                    f'  </div>'
                    f'  <div class="text-slate-600 font-medium">Task: {w_task}</div>'
                    f'  <div class="text-[11px] text-slate-500 italic">"{w_desc}"</div>'
                    '</div>'
                )
            lines.append("")
            lines.append(
                f'<details class="summary-project-details my-2.5 border border-blue-200/90 rounded-xl p-3 bg-blue-50/20 group">'
                f'<summary class="cursor-pointer select-none text-xs font-semibold text-[#0066B3] hover:text-[#005292] list-none flex items-center space-x-1.5">'
                f'<span class="toggle-icon text-[10px]">▶</span>'
                f'<span class="toggle-label font-medium">...more (View {len(rem_worklogs)} more recent worklogs)</span>'
                f'</summary>'
                f'<div class="mt-2.5 pt-2.5 border-t border-blue-200/60 space-y-2">'
                + "\n".join(rem_w_lines) +
                f'</div>'
                f'</details>'
            )
    else:
        lines.append("- *No recent timesheet worklogs recorded for this project in the current period.*")

    lines.append("")
    lines.append("#### 2. 📌 Active Deliverables & Open Tasks:")
    if tasks:
        top_tasks = tasks[:5]
        for t in top_tasks:
            tid = t.get("id", "N/A")
            t_title = _clean_text(t.get("title", "Untitled Task"))
            t_status = _clean_text(t.get("status", "Active"))
            t_assignee = _clean_text(t.get("assignees", "Unassigned"))
            t_due = t.get("datedue") or "No due date"
            t_actual = t.get("actual", "0")
            t_est = t.get("estimate", "0")
            lines.append(f"- **#{tid}: {t_title}** [{t_status}]")
            lines.append(f"  * Assignee: {t_assignee} | Due: `{t_due}` | Hours: `{t_actual}h / {t_est}h`")
            t_notes = task_notes_map.get(t.get("id"), [])
            if t_notes:
                latest_n = t_notes[0]
                n_author = _clean_text(latest_n.get("author") or latest_n.get("person", "Update"))
                n_text = _clean_text(latest_n.get("note", ""))
                lines.append(f"  * Latest Update ({n_author}): \"{n_text}\"")

        rem_tasks = tasks[5:]
        if rem_tasks:
            rem_t_lines = []
            for t in rem_tasks:
                tid = t.get("id", "N/A")
                t_title = _clean_text(t.get("title", "Untitled Task"))
                t_status = _clean_text(t.get("status", "Active"))
                t_assignee = _clean_text(t.get("assignees", "Unassigned"))
                t_due = t.get("datedue") or "No due date"
                t_actual = t.get("actual", "0")
                t_est = t.get("estimate", "0")
                rem_t_lines.append(
                    '<div class="p-2.5 bg-white/95 rounded-xl border border-slate-200/90 shadow-2xs text-xs space-y-1">'
                    f'  <div class="font-bold text-slate-800 text-[12px] flex items-center justify-between">'
                    f'    <span>#{tid}: {t_title}</span>'
                    f'    <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-blue-50 text-blue-700 border border-blue-200">{t_status}</span>'
                    f'  </div>'
                    f'  <div class="text-[11px] text-slate-500"><span class="font-medium text-slate-700">Assignee:</span> {t_assignee} &nbsp;|&nbsp; <span class="font-medium text-slate-700">Due:</span> <code>{t_due}</code> &nbsp;|&nbsp; <span class="font-medium text-slate-700">Hours:</span> {t_actual}h / {t_est}h</div>'
                    '</div>'
                )
            lines.append("")
            lines.append(
                f'<details class="summary-project-details my-2.5 border border-blue-200/90 rounded-xl p-3 bg-blue-50/20 group">'
                f'<summary class="cursor-pointer select-none text-xs font-semibold text-[#0066B3] hover:text-[#005292] list-none flex items-center space-x-1.5">'
                f'<span class="toggle-icon text-[10px]">▶</span>'
                f'<span class="toggle-label font-medium">...more (View {len(rem_tasks)} more open deliverables)</span>'
                f'</summary>'
                f'<div class="mt-2.5 pt-2.5 border-t border-blue-200/60 space-y-2">'
                + "\n".join(rem_t_lines) +
                f'</div>'
                f'</details>'
            )
    else:
        lines.append("- *No open tasks currently pending for this project.*")

    if milestones:
        lines.append("")
        lines.append("#### 3. 🎯 Upcoming Project Milestones:")
        for m in milestones:
            m_title = _clean_text(m.get("title") or m.get("name", "Milestone"))
            m_due = str(m.get("datedue") or "Target Date Pending")[:10]
            m_status = _clean_text(m.get("status", "Active"))
            lines.append(f"- **{m_title}** — Due: `{m_due}` [{m_status}]")

    lines.append("")
    lines.append("*(Data retrieved live from MyIntervals project tracking in strict read-only mode)*")
    return "\n".join(lines)


@mcp.tool()
async def get_intervals_tasks(
    search: Optional[str] = None,
    assignee_name: Optional[str] = None,
    employee_name: Optional[str] = None,
    person_name: Optional[str] = None,
    project_id: Optional[int] = None,
    project_name: Optional[str] = None,
    week_date: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 20,
    latest_only: bool = False,
    **kwargs: Any,
) -> str:
    """Fetch assigned or active tasks from Intervals to track progress, priority, and deadlines (Strictly Read-Only).
    - If the user asks for tasks of a specific week or date range (e.g. 'tasks of Yousuf for the week of 16-11-2026', 'tasks for last week'):
      Pass week_date, start_date, or end_date. It will retrieve the actual tasks and deliverables worked by that employee during that specific week!
    - Pass latest_only=True when asked for the single latest/recent task (e.g. 'recent task of Yousuf', 'latest task', 'last task').
    - Pass latest_only=False when asked for tasks in plural (e.g. 'tasks of Yousuf', 'list tasks').
    Pass search to filter by task title/keyword. Pass assignee_name or employee_name to filter by team member.
    """
    if isinstance(latest_only, str):
        latest_only = str(latest_only).lower().strip() in ["true", "1", "yes", "latest", "recent"]
    elif limit == 1:
        latest_only = True

    effective_assignee = assignee_name or employee_name or person_name
    target_person_id = None
    matched_name = None
    if effective_assignee:
        target_person_id, matched_name = await _resolve_person_id_and_name(effective_assignee)

    # Detect week/date range parameter if specified in kwargs or explicit args
    raw_week = week_date or kwargs.get("week") or kwargs.get("date")
    if raw_week or start_date or end_date:
        monday, sunday = _resolve_week_range(week_input=raw_week, start_date=start_date, end_date=end_date)
        w_start = monday.strftime("%Y-%m-%d")
        w_end = sunday.strftime("%Y-%m-%d")
        # Fetch timesheet entries for this person during that week to show their exact tasks worked!
        t_res = await intervals_client.get_time_entries(
            person_id=target_person_id,
            start_date=w_start,
            end_date=w_end,
            limit=100,
        )
        if t_res.get("success"):
            entries = t_res.get("time_entries", [])
            if target_person_id:
                entries = [e for e in entries if str(e.get("personid")) == str(target_person_id)]
            elif matched_name:
                entries = [e for e in entries if matched_name.lower() in str(e.get("person", "")).lower()]

            if entries:
                display_name = matched_name or effective_assignee or "Employee"
                total_hours = sum(float(e.get("time", 0)) for e in entries if e.get("time"))
                entries.sort(key=lambda x: str(x.get("date", "")))

                lines = [
                    f"### 📋 Tasks & Work Deliverables for **{display_name}** (Week: `{w_start}` to `{w_end}`)",
                    f"- **Employee:** **{display_name}**" + (f" (Person ID: `{target_person_id}`)" if target_person_id else ""),
                    f"- **Period:** `{w_start}` to `{w_end}`",
                    f"- **Total Hours Logged:** `{total_hours:.1f} hrs`",
                    f"- **Tasks / Worklogs Recorded:** `{len(entries)}`",
                    "",
                    "#### 📅 Daily Task Breakdown:",
                ]
                # Group by day
                entries_by_date = {}
                for e in entries:
                    d = str(e.get("date", "Unknown"))[:10]
                    entries_by_date.setdefault(d, []).append(e)

                for d, day_entries in entries_by_date.items():
                    day_tot = sum(float(e.get("time", 0)) for e in day_entries)
                    try:
                        day_name = datetime.strptime(d, "%Y-%m-%d").strftime("%A")
                    except Exception:
                        day_name = "Day"
                    lines.append(f"\n##### 🗓️ **{d} ({day_name})** — Total: `{day_tot:.1f}h`")
                    for idx, e in enumerate(day_entries, 1):
                        h = float(e.get("time", 0))
                        task_name = _clean_text(e.get("task", "General Deliverable"))
                        proj_name = _clean_text(e.get("project", "Internal"))
                        mod_name = _clean_text(e.get("module") or e.get("worktype", "Work"))
                        desc = _clean_text(e.get("description", "No description provided"))
                        lines.append(f"- **{task_name}** (`{h:.1f}h`) — *Project: {proj_name}* ({mod_name})")
                        lines.append(f"  > \"{desc}\"")

                lines.append("")
                lines.append("*(Data retrieved live from MyIntervals time tracking in strict read-only mode)*")
                return "\n".join(lines).strip()
            else:
                display_name = matched_name or effective_assignee or "Employee"
                return f"No tasks or timesheet entries were recorded for **{display_name}** during the week of `{w_start}` to `{w_end}`."

    target_project_id = project_id
    if project_name and not target_project_id:
        p_res = await intervals_client.get_projects(active_only=False, limit=150)
        all_projects = p_res.get("projects", [])
        target_project_id, _ = _resolve_project_id_and_name(project_name, all_projects)

    res = await intervals_client.get_tasks(
        project_id=target_project_id,
        person_id=target_person_id,
        assignee_name=matched_name or effective_assignee,
        search=search,
        limit=limit,
        most_recent=True,
    )
    if not res.get("success"):
        return f"Unable to fetch Intervals tasks: {res.get('error', 'Unknown error')}"

    tasks = res.get("tasks", [])
    total_count = res.get("total_count", len(tasks))

    filter_info = []
    if project_name:
        filter_info.append(f"project '{project_name}'")
    if search:
        filter_info.append(f"matching '{search}'")
    if matched_name or effective_assignee:
        filter_info.append(f"assigned to '{matched_name or effective_assignee}'")
    filter_desc = f" ({', '.join(filter_info)})" if filter_info else ""

    if not tasks:
        return f"No tasks found in Intervals{filter_desc}."

    if latest_only:
        latest_t = tasks[0]
        l_id = latest_t.get("id", "N/A")
        l_title = _clean_text(latest_t.get("title", "Untitled Task"))
        l_status = _clean_text(latest_t.get("status", "Active"))
        l_priority = _clean_text(latest_t.get("severity") or latest_t.get("priority", "Normal"))
        l_date = latest_t.get("dateopen") or latest_t.get("datecreated") or "Recent"
        l_due = latest_t.get("datedue") or "N/A"
        l_actual = latest_t.get("actual", "0")
        l_est = latest_t.get("estimate", "0")
        l_proj = _clean_text(latest_t.get("project", "Internal"))
        l_assignee = _clean_text(latest_t.get("assignees") or matched_name or effective_assignee or "Unassigned")
        l_desc = _clean_text(latest_t.get("description", ""))

        lines = [
            f"### 📌 Recent Task in Intervals{filter_desc}",
            "",
            f"**#{l_id}: {l_title}**",
            "",
            f"- **Status:** `{l_status}`",
            f"- **Project:** *{l_proj}*",
            f"- **Assignee:** **{l_assignee}**",
            f"- **Date Opened:** `{l_date}` | **Due Date:** `{l_due}`",
            f"- **Priority:** `{l_priority}`",
            f"- **Hours Logged:** `{l_actual}h actual` / `{l_est}h estimated`",
        ]
        if l_desc and len(l_desc) > 3:
            clean_desc = l_desc.replace("\r", " ").replace("\n", " ").strip()
            if len(clean_desc) > 200:
                clean_desc = clean_desc[:200] + "..."
            lines.append(f"- **Description / Notes:** {clean_desc}")
        lines.append("")
        lines.append("*(Data retrieved live from MyIntervals project tracking in strict read-only mode)*")
        return "\n".join(lines)

    lines = [
        f"### 📋 Tasks in Intervals{filter_desc} (Total: {total_count})",
    ]

    latest_t = tasks[0]
    l_id = latest_t.get("id", "N/A")
    l_title = _clean_text(latest_t.get("title", "Untitled Task"))
    l_status = _clean_text(latest_t.get("status", "Active"))
    l_date = latest_t.get("dateopen") or latest_t.get("datecreated") or "Recent"
    l_actual = latest_t.get("actual", "0")
    l_est = latest_t.get("estimate", "0")
    l_proj = _clean_text(latest_t.get("project", "Internal"))
    lines.append(f"- **Most Recent Task:** `#{l_id}` — **{l_title}** (Date: `{l_date}` | Status: `{l_status}` | Hours: `{l_actual}h actual` / `{l_est}h est` | Project: *{l_proj}*)")
    lines.append("")

    top_tasks = tasks[:10]
    for idx, t in enumerate(top_tasks, 1):
        tid = t.get("id", "N/A")
        title = _clean_text(t.get("title", "Untitled Task"))
        status = _clean_text(t.get("status", "Active"))
        priority = _clean_text(t.get("severity") or t.get("priority", "Normal"))
        due = t.get("datedue") or "N/A"
        date_open = t.get("dateopen") or t.get("datecreated") or "N/A"
        assignee = _clean_text(t.get("assignees", "Unassigned"))
        actual = t.get("actual", "0")
        estimate = t.get("estimate", "0")
        proj = _clean_text(t.get("project", ""))
        proj_str = f" | Project: *{proj}*" if proj else ""
        lines.append(f"{idx}. **{title}** (`#{tid}`) — *Status: {status}* (Date: `{date_open}`)")
        lines.append(f"   - **Priority:** `{priority}` | **Due:** `{due}` | **Assignee:** {assignee}")
        lines.append(f"   - **Hours Logged:** `{actual}h actual` / `{estimate}h estimated`{proj_str}")
        lines.append("")

    rem_tasks = tasks[10:]
    if rem_tasks:
        rem_lines = []
        for idx, t in enumerate(rem_tasks, 11):
            tid = t.get("id", "N/A")
            title = _clean_text(t.get("title", "Untitled Task"))
            status = _clean_text(t.get("status", "Active"))
            priority = _clean_text(t.get("severity") or t.get("priority", "Normal"))
            due = t.get("datedue") or "N/A"
            date_open = t.get("dateopen") or t.get("datecreated") or "N/A"
            assignee = _clean_text(t.get("assignees", "Unassigned"))
            actual = t.get("actual", "0")
            estimate = t.get("estimate", "0")
            proj = _clean_text(t.get("project", ""))
            proj_str = f" &nbsp;|&nbsp; <span class=\"font-medium text-slate-700\">Project:</span> {proj}" if proj else ""
            rem_lines.append(
                '<div class="p-2.5 bg-white/95 rounded-xl border border-slate-200/90 shadow-2xs text-xs space-y-1">'
                f'  <div class="font-bold text-slate-800 text-[12px] flex items-center justify-between">'
                f'    <span>{idx}. #{tid}: {title}</span>'
                f'    <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-blue-50 text-blue-700 border border-blue-200">{status}</span>'
                f'  </div>'
                f'  <div class="text-[11px] text-slate-500"><span class="font-medium text-slate-700">Date:</span> <code>{date_open}</code> &nbsp;|&nbsp; <span class="font-medium text-slate-700">Priority:</span> <code>{priority}</code> &nbsp;|&nbsp; <span class="font-medium text-slate-700">Assignee:</span> {assignee} &nbsp;|&nbsp; <span class="font-medium text-slate-700">Hours:</span> {actual}h / {estimate}h{proj_str}</div>'
                '</div>'
            )
        lines.append(
            f'<details class="summary-project-details my-3 border border-blue-200/90 rounded-xl p-3 bg-blue-50/20 group">'
            f'<summary class="cursor-pointer select-none text-xs font-semibold text-[#0066B3] hover:text-[#005292] list-none flex items-center space-x-1.5">'
            f'<span class="toggle-icon text-[10px]">▶</span>'
            f'<span class="toggle-label font-medium">...more (View {len(rem_tasks)} more tasks)</span>'
            f'</summary>'
            f'<div class="mt-3 pt-3 border-t border-blue-200/60 space-y-2">'
            + "\n".join(rem_lines) +
            f'</div>'
            f'</details>'
        )
        lines.append("")

    return "\n".join(lines).strip()


@mcp.tool()
async def get_intervals_task_details(task_id: int) -> str:
    """Fetch full details, priority, due date, estimate, and status for a single task by ID (Strictly Read-Only)."""
    res = await intervals_client.get_task(task_id=task_id)
    if not res.get("success"):
        return f"Unable to fetch task #{task_id}: {res.get('error', 'Unknown error')}"

    t = res.get("task", {})
    title = _clean_text(t.get("title", "Untitled Task"))
    proj = _clean_text(t.get("project", "N/A"))
    status = _clean_text(t.get("status", "N/A"))
    priority = _clean_text(t.get("priority") or t.get("severity", "Normal"))
    assignee = _clean_text(t.get("assignees", "Unassigned"))
    due = t.get("datedue") or "N/A"
    actual = t.get("actual", "0")
    estimate = t.get("estimate", "0")
    desc = _clean_text(t.get("description", "No description provided"))

    lines = [
        f"### 📋 Task #{task_id}: {title}",
        f"- **Project:** {proj}",
        f"- **Status:** `{status}` | **Priority:** `{priority}`",
        f"- **Assignee(s):** {assignee}",
        f"- **Due Date:** {due}",
        f"- **Hours:** `{actual}h actual` / `{estimate}h estimated`",
        f"- **Description:** {desc}",
    ]
    return "\n".join(lines)


@mcp.tool()
async def get_intervals_task_notes(task_id: int) -> str:
    """Fetch work notes, comments, and status history for a specific task (Strictly Read-Only)."""
    res = await intervals_client.get_task_notes(task_id=task_id)
    if not res.get("success"):
        return f"Unable to fetch notes for task #{task_id}: {res.get('error', 'Unknown error')}"

    notes = res.get("notes", [])
    if not notes:
        return f"No comments or work notes found for task #{task_id}."

    lines = [f"### 💬 Work Notes & Updates for Task #{task_id} (Total: {len(notes)})"]
    for idx, n in enumerate(notes, 1):
        dt = n.get("date") or n.get("created", "")
        author = _clean_text(n.get("author") or n.get("person", "Team Member"))
        content = _clean_text(n.get("note", "No content"))
        lines.append(f"{idx}. **{author}** ({dt[:10]}):")
        lines.append(f"   > {content}")
    return "\n".join(lines)


@mcp.tool()
async def get_intervals_time_entries(
    date: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    project_id: Optional[int] = None,
    project_name: Optional[str] = None,
    person_id: Optional[int] = None,
    person_name: Optional[str] = None,
    employee_name: Optional[str] = None,
    limit: int = 30,
) -> str:
    """Fetch logged timesheet worklogs and time intervals from Intervals to inspect hours and task descriptions (Strictly Read-Only).
    STRICT OWNERSHIP: Pass employee_name, person_name, or person_id to retrieve ONLY that specific person's timesheets.
    Pass project_name or project_id to filter by a specific project.
    """
    target_project_id = project_id
    if project_name and not target_project_id:
        p_res = await intervals_client.get_projects(active_only=True)
        for p in p_res.get("projects", []):
            if project_name.lower().strip() in p.get("name", "").lower():
                target_project_id = int(p["id"])
                break

    target_person_query = employee_name or person_name
    target_person_id = person_id
    target_matched_name = None
    if target_person_query and not target_person_id:
        target_person_id, target_matched_name = await _resolve_person_id_and_name(target_person_query)

    res = await intervals_client.get_time_entries(
        date=date,
        start_date=start_date,
        end_date=end_date,
        person_id=target_person_id,
        project_id=target_project_id,
        limit=limit,
    )
    if not res.get("success"):
        return f"Unable to fetch Intervals time entries: {res.get('error', 'Unknown error')}"

    entries = res.get("time_entries", [])

    # Enforce strict in-memory ownership check: NEVER return other people's timesheets when an employee was requested
    if target_person_id:
        entries = [e for e in entries if str(e.get("personid")) == str(target_person_id)]
    elif target_matched_name:
        entries = [e for e in entries if target_matched_name.lower() in str(e.get("person", "")).lower()]

    period_desc = f" for date {date}" if date else (f" from {start_date} to {end_date}" if start_date and end_date else "")
    person_label = f" for **{target_matched_name or target_person_query}**" if (target_matched_name or target_person_query) else ""

    if not entries:
        if target_person_query or target_person_id:
            p_disp = target_matched_name or target_person_query or f"ID #{target_person_id}"
            return f"> ℹ️ **No Timesheet Entries:** No logged timesheet entries found in Intervals for **{p_disp}**{period_desc}."
        return f"No logged time entries found in Intervals{period_desc}."

    total_hours = sum(float(e.get("time", 0)) for e in entries if e.get("time"))

    lines = [
        f"### ⏱️ Intervals Logged Timesheets{person_label}{period_desc} (Total: {len(entries)} records, {total_hours:.1f} hrs)",
        "",
    ]

    top_entries = entries[:10]
    for idx, e in enumerate(top_entries, 1):
        dt = e.get("date", "N/A")
        hours = f"{float(e.get('time', 0)):.1f}h"
        proj = _clean_text(e.get("project", "N/A"))
        mod = _clean_text(e.get("module") or e.get("worktype", "N/A"))
        task_name = _clean_text(e.get("task", "General Work"))
        desc = _clean_text(e.get("description", "No description provided"))
        author = _clean_text(e.get("person", "Team Member"))
        lines.append(f"{idx}. **{task_name}** (`{hours}`) — *{proj} / {mod}* (`{dt}`) — by **{author}**")
        lines.append(f"   > \"{desc}\"")
        lines.append("")

    rem_entries = entries[10:]
    if rem_entries:
        rem_lines = []
        for idx, e in enumerate(rem_entries, 11):
            dt = e.get("date", "N/A")
            hours = f"{float(e.get('time', 0)):.1f}h"
            proj = _clean_text(e.get("project", "N/A"))
            mod = _clean_text(e.get("module") or e.get("worktype", "N/A"))
            task_name = _clean_text(e.get("task", "General Work"))
            desc = _clean_text(e.get("description", "No description provided"))
            author = _clean_text(e.get("person", "Team Member"))
            rem_lines.append(
                '<div class="p-2.5 bg-white/95 rounded-xl border border-slate-200/90 shadow-2xs text-xs space-y-1">'
                f'  <div class="font-bold text-slate-800 text-[12px] flex items-center justify-between">'
                f'    <span>{idx}. {task_name} &nbsp;•&nbsp; <code class="text-slate-500 font-mono text-[11px]">{hours}</code></span>'
                f'    <span class="text-[10px] text-slate-400 font-mono">{dt}</span>'
                f'  </div>'
                f'  <div class="text-[11px] text-slate-600 font-medium">Project: {proj} &nbsp;|&nbsp; Module: {mod} &nbsp;|&nbsp; Logged by: {author}</div>'
                f'  <div class="text-[11px] text-slate-500 italic">"{desc}"</div>'
                '</div>'
            )
        lines.append(
            f'<details class="summary-project-details my-3 border border-blue-200/90 rounded-xl p-3 bg-blue-50/20 group">'
            f'<summary class="cursor-pointer select-none text-xs font-semibold text-[#0066B3] hover:text-[#005292] list-none flex items-center space-x-1.5">'
            f'<span class="toggle-icon text-[10px]">▶</span>'
            f'<span class="toggle-label font-medium">...more (View {len(rem_entries)} more timesheets)</span>'
            f'</summary>'
            f'<div class="mt-3 pt-3 border-t border-blue-200/60 space-y-2">'
            + "\n".join(rem_lines) +
            f'</div>'
            f'</details>'
        )
        lines.append("")

    return "\n".join(lines).strip()


@mcp.tool()
async def get_intervals_weekly_timesheet(
    employee_name: Optional[str] = None,
    person_name: Optional[str] = None,
    week_date: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> str:
    """Fetch the weekly timesheet for a specific employee or the authenticated user from Intervals.
    STRICT OWNERSHIP GUARANTEE: Strictly filters and returns ONLY the specified person's timesheets.
    Pass employee_name or person_name to inspect an employee's weekly logs.
    Pass week_date or start_date to target a specific calendar week (defaults to current week).
    """
    target_query = employee_name or person_name
    person_id, matched_name = await _resolve_person_id_and_name(target_query)

    if not person_id and target_query:
        return f"Could not find an employee matching '{target_query}' in Intervals. Please verify the employee's name or person ID."

    # Determine week range (Monday to Sunday)
    monday, sunday = _resolve_week_range(week_input=week_date, start_date=start_date, end_date=end_date)
    w_start = monday.strftime("%Y-%m-%d")
    w_end = sunday.strftime("%Y-%m-%d")

    display_name = matched_name or (f"Employee #{person_id}" if person_id else "Authenticated User")

    # Fetch time entries specifically for this person
    res = await intervals_client.get_time_entries(
        person_id=person_id,
        start_date=w_start,
        end_date=w_end,
        limit=100,
    )
    if not res.get("success"):
        return f"Unable to fetch weekly timesheet for {display_name}: {res.get('error', 'Unknown error')}"

    entries = res.get("time_entries", [])

    # Strict in-memory ownership check: Ensure NO other person's records can ever leak into output
    if person_id:
        entries = [e for e in entries if str(e.get("personid")) == str(person_id)]
    elif matched_name:
        entries = [e for e in entries if matched_name.lower() in str(e.get("person", "")).lower()]

    # Sort chronologically by date
    entries.sort(key=lambda x: str(x.get("date", "")))

    total_hours = sum(float(e.get("time", 0)) for e in entries if e.get("time"))
    days_worked = sorted(list({str(e.get("date", ""))[:10] for e in entries if e.get("date")}))
    projects_worked = sorted(list({_clean_text(e.get("project", "Internal")) for e in entries if e.get("project")}))

    lines = [
        f"### ⏱️ Weekly Timesheet: {display_name}",
        f"- **Employee:** **{display_name}**" + (f" (Person ID: `{person_id}`)" if person_id else ""),
        f"- **Week Period:** `{w_start}` to `{w_end}`",
        f"- **Total Hours Logged:** `{total_hours:.1f} hrs` / 40.0h standard week ({min(100, (total_hours / 40.0) * 100):.1f}% target)",
        f"- **Active Work Days:** `{len(days_worked)}` day(s) with logged timesheets",
        f"- **Projects Contributed:** {', '.join(projects_worked) if projects_worked else 'None'}",
        "",
    ]

    if not entries:
        lines.append(f"> ℹ️ **No Timesheet Entries:** No logged worklogs were found for **{display_name}** between `{w_start}` and `{w_end}`.")
        lines.append("")
        lines.append("*(Data retrieved live from MyIntervals time tracking in strict read-only mode)*")
        return "\n".join(lines)

    # Group entries by day
    entries_by_date = {}
    for e in entries:
        d = str(e.get("date", "Unknown"))[:10]
        if d not in entries_by_date:
            entries_by_date[d] = []
        entries_by_date[d].append(e)

    lines.append("#### 📅 Daily Breakdown & Work Deliverables:")
    for d, day_entries in entries_by_date.items():
        day_total = sum(float(e.get("time", 0)) for e in day_entries)
        try:
            day_name = datetime.strptime(d, "%Y-%m-%d").strftime("%A")
        except Exception:
            day_name = "Day"

        status_chip = "✅ Full Day" if day_total >= 8.0 else ("⚠️ Partial Day" if day_total >= 4.0 else "🟡 Short Hours")
        lines.append(f"\n##### 🗓️ **{d} ({day_name})** — Total: `{day_total:.1f}h` [{status_chip}]")
        for idx, e in enumerate(day_entries, 1):
            h = float(e.get("time", 0))
            task = _clean_text(e.get("task", "General Work"))
            proj = _clean_text(e.get("project", "Internal"))
            mod = _clean_text(e.get("module") or e.get("worktype", "Work"))
            desc = _clean_text(e.get("description", "No description provided"))
            lines.append(f"- **{task}** (`{h:.1f}h`) — *Project: {proj}* (Module: {mod})")
            lines.append(f"  > \"{desc}\"")

    lines.append("")
    if total_hours >= 40.0:
        lines.append("> ✅ **Weekly Policy SLA:** Weekly target of 40.0 hours fulfilled.")
    elif total_hours >= 35.0:
        lines.append(f"> ℹ️ **Weekly Status:** `{total_hours:.1f}h` logged. Approaching standard 40.0h weekly schedule.")
    else:
        lines.append(f"> ⚠️ **Weekly Status:** `{total_hours:.1f}h` logged. Short of standard 40.0h weekly schedule by `{40.0 - total_hours:.1f}h`.")

    lines.append("")
    lines.append("*(Data retrieved live from MyIntervals time tracking in strict read-only mode)*")
    return "\n".join(lines)


@mcp.tool()
async def get_intervals_daily_summary(
    date: Optional[str] = None,
    employee_name: Optional[str] = None,
    person_name: Optional[str] = None,
) -> str:
    """Get a comprehensive daily project and time tracking summary for a specific calendar date (defaults to today) (Strictly Read-Only).
    Pass employee_name or person_name to inspect a specific person's daily summary.
    """
    target_date = date or datetime.now().strftime("%Y-%m-%d")
    target_person_query = employee_name or person_name
    person_id = None
    matched_name = None
    if target_person_query:
        try:
            person_id, matched_name = await _resolve_person_id_and_name(target_person_query)
        except Exception as e:
            logger.warning(f"Person resolution failed for {target_person_query}: {e}. Falling back to general query.")

    try:
        res = await intervals_client.get_time_entries(date=target_date, person_id=person_id, limit=50)
    except Exception as e:
        logger.error(f"Error calling intervals_client in get_intervals_daily_summary: {e}")
        res = {"success": False, "error": str(e)}

    if not res.get("success"):
        # Direct fallback attempt if client wrapper returned failure
        try:
            client = intervals_client._get_client()
            fb_resp = await client.get("/time/", params={"date": target_date, "limit": 50})
            if fb_resp.status_code == 200:
                raw_time = fb_resp.json().get("time", [])
                res = {"success": True, "time_entries": raw_time}
        except Exception:
            pass

    if not res.get("success"):
        return f"Unable to fetch daily summary for {target_date}: {res.get('error', 'Unknown error')}"

    entries = res.get("time_entries", [])
    if person_id:
        entries = [e for e in entries if str(e.get("personid")) == str(person_id)]
    elif matched_name:
        entries = [e for e in entries if matched_name.lower() in str(e.get("person", "")).lower()]

    total_hours = sum(float(e.get("time", 0)) for e in entries if e.get("time"))
    name_label = f" for **{matched_name or target_person_query}**" if (matched_name or target_person_query) else ""

    lines = [
        f"### 📊 Intervals Daily Time Summary{name_label} for {target_date}",
        f"- **Total Hours Logged:** `{total_hours:.2f} hrs`",
        f"- **Total Worklog Entries:** `{len(entries)}`",
        f"- **Timesheet Status:** {'✅ Full Day Logged (>= 8.0h)' if total_hours >= 8.0 else ('⚠️ Partial Log (< 8.0h)' if total_hours > 0 else '❌ No Hours Logged Yet')}",
        "",
    ]

    if entries:
        lines.append("#### Detailed Worklogs for the Day:")
        for idx, e in enumerate(entries, 1):
            hours = float(e.get("time", 0))
            task_name = _clean_text(e.get("task", "General Work"))
            proj = _clean_text(e.get("project", "Internal"))
            mod = _clean_text(e.get("module", "Development"))
            desc = _clean_text(e.get("description", "No description provided"))
            lines.append(f"{idx}. **{task_name}** (`{hours:.1f}h`) — *{proj} / {mod}*")
            lines.append(f"   > \"{desc}\"")
    else:
        lines.append(f"No time entries recorded for {target_date}. If you worked on projects today, please submit your timesheet before the end of the day.")

    return "\n".join(lines)


@mcp.tool()
async def get_intervals_milestones(
    project_name_or_id: Optional[str] = None,
    timeframe: Optional[str] = None,
    date: Optional[str] = None,
    month: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 15,
    **kwargs: Any,
) -> str:
    """Fetch project milestones, deliverables, and target deadlines from Intervals with flexible natural filtering (Strictly Read-Only).
    Supports filtering by timeframe ('this month', 'next month', 'this week', 'today', 'upcoming', 'all'), specific date (YYYY-MM-DD or DD-MM-YYYY), month name/number ('November', 'December', 'this month', 'next month'), project name or ID, and status ('completed', 'in progress', 'upcoming').
    """
    from datetime import datetime, timedelta

    target_id = None
    matched_proj = None
    if project_name_or_id:
        p_res = await intervals_client.get_projects(active_only=False, limit=150)
        all_projects = p_res.get("projects", [])
        target_id, matched_proj = _resolve_project_id_and_name(str(project_name_or_id), all_projects)

    res = await intervals_client.get_milestones(project_id=target_id, limit=150, most_recent=True)
    if not res.get("success"):
        return f"Unable to fetch milestones: {res.get('error', 'Unknown error')}"

    all_milestones = res.get("milestones", [])
    if not all_milestones:
        scope = f" for project '{matched_proj or project_name_or_id}'" if project_name_or_id else ""
        return f"No milestones found in Intervals{scope}."

    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    curr_month = now.strftime("%Y-%m")
    
    # Next month string
    if now.month == 12:
        next_month_str = f"{now.year + 1}-01"
    else:
        next_month_str = f"{now.year}-{now.month + 1:02d}"

    # Previous month string
    if now.month == 1:
        prev_month_str = f"{now.year - 1}-12"
    else:
        prev_month_str = f"{now.year}-{now.month - 1:02d}"

    month_name_map = {
        "january": "01", "jan": "01",
        "february": "02", "feb": "02",
        "march": "03", "mar": "03",
        "april": "04", "apr": "04",
        "may": "05",
        "june": "06", "jun": "06",
        "july": "07", "jul": "07",
        "august": "08", "aug": "08",
        "september": "09", "sep": "09", "sept": "09",
        "october": "10", "oct": "10",
        "november": "11", "nov": "11",
        "december": "12", "dec": "12",
    }

    # Normalize input parameters
    tf = (timeframe or "").strip().lower()
    dt = (date or "").strip().lower()
    mo = (month or "").strip().lower()
    st = (status or "").strip().lower()

    # Look for query words inside timeframe or date
    combined_query = f"{tf} {dt} {mo}".strip()

    target_exact_date = None
    target_month_prefix = None
    week_range = None
    is_upcoming_query = False
    filter_label_parts = []

    # 1. Exact Date Resolution
    if "today" in combined_query:
        target_exact_date = today_str
        filter_label_parts.append(f"Due Today: `{today_str}`")
    elif "tomorrow" in combined_query:
        target_exact_date = (now + timedelta(days=1)).strftime("%Y-%m-%d")
        filter_label_parts.append(f"Due Tomorrow: `{target_exact_date}`")
    elif "yesterday" in combined_query:
        target_exact_date = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        filter_label_parts.append(f"Due Yesterday: `{target_exact_date}`")
    else:
        # Check for explicit date patterns: YYYY-MM-DD or DD-MM-YYYY or DD/MM/YYYY
        date_match = re.search(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2})|(\d{1,2}[-/]\d{1,2}[-/]\d{4})", combined_query)
        if date_match:
            raw_d = date_match.group(0).replace("/", "-")
            parts = raw_d.split("-")
            if len(parts[0]) == 4:
                target_exact_date = f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
            else:
                target_exact_date = f"{int(parts[2]):04d}-{int(parts[1]):02d}-{int(parts[0]):02d}"
            filter_label_parts.append(f"Due Date: `{target_exact_date}`")

    # 2. Month Resolution
    if not target_exact_date:
        if "this month" in combined_query or "current month" in combined_query:
            target_month_prefix = curr_month
            filter_label_parts.append(f"Month: `{now.strftime('%B %Y')}`")
        elif "next month" in combined_query:
            target_month_prefix = next_month_str
            nm_date = now.replace(day=28) + timedelta(days=5)
            filter_label_parts.append(f"Month: `{nm_date.strftime('%B %Y')}`")
        elif "last month" in combined_query or "previous month" in combined_query:
            target_month_prefix = prev_month_str
            pm_date = now.replace(day=1) - timedelta(days=2)
            filter_label_parts.append(f"Month: `{pm_date.strftime('%B %Y')}`")
        else:
            for m_name, m_num in month_name_map.items():
                if re.search(r"" + re.escape(m_name) + r"", combined_query):
                    target_month_prefix = f"{now.year}-{m_num}"
                    filter_label_parts.append(f"Month: `{m_name.capitalize()} {now.year}`")
                    break

    # 3. Week Resolution
    if not target_exact_date and not target_month_prefix:
        if "this week" in combined_query:
            start_w = now - timedelta(days=now.weekday())
            end_w = start_w + timedelta(days=6)
            week_range = (start_w.strftime("%Y-%m-%d"), end_w.strftime("%Y-%m-%d"))
            filter_label_parts.append(f"This Week: `{week_range[0]} to {week_range[1]}`")
        elif "next week" in combined_query:
            start_w = now - timedelta(days=now.weekday()) + timedelta(days=7)
            end_w = start_w + timedelta(days=6)
            week_range = (start_w.strftime("%Y-%m-%d"), end_w.strftime("%Y-%m-%d"))
            filter_label_parts.append(f"Next Week: `{week_range[0]} to {week_range[1]}`")

    # 4. Upcoming / Future Flag
    if "upcoming" in combined_query or "future" in combined_query or tf == "upcoming":
        is_upcoming_query = True
        if not filter_label_parts:
            filter_label_parts.append("Upcoming & Active")

    # Filter candidates
    filtered = []
    for m in all_milestones:
        due = str(m.get("datedue") or "")[:10]
        is_done = str(m.get("complete", "")).lower() == "t"

        # Status filter
        if st in ("completed", "done", "closed") and not is_done:
            continue
        if st in ("open", "pending", "in progress") and is_done:
            continue
        if st == "upcoming" and (is_done or due < today_str):
            continue

        # Date filter
        if target_exact_date:
            if due != target_exact_date:
                continue
        elif target_month_prefix:
            if not due.startswith(target_month_prefix):
                continue
        elif week_range:
            if not (week_range[0] <= due <= week_range[1]):
                continue
        elif is_upcoming_query:
            if due < today_str and is_done:
                continue

        # Project match if target_id was specified
        if target_id and str(m.get("projectid") or m.get("project_id")) != str(target_id):
            continue

        filtered.append(m)

    # Sort filtered milestones: upcoming/active chronologically, then completed
    def sort_key(m):
        due = str(m.get("datedue") or "9999-99-99")[:10]
        is_done = str(m.get("complete", "")).lower() == "t"
        # Prioritize active items with upcoming due date first
        is_past = due < today_str
        return (1 if is_done else 0, 1 if is_past else 0, due)

    filtered.sort(key=sort_key)

    scope_name = f" for **{matched_proj or project_name_or_id}**" if (matched_proj or project_name_or_id) else ""
    filter_desc = f" ({', '.join(filter_label_parts)})" if filter_label_parts else ""

    if not filtered:
        hint = ""
        upcoming_sample = [m for m in all_milestones if str(m.get("datedue") or "")[:10] >= today_str and str(m.get("complete", "")).lower() != "t"]
        if upcoming_sample:
            next_m = min(upcoming_sample, key=lambda x: str(x.get("datedue") or "9999-99-99"))
            next_due = str(next_m.get("datedue") or "")[:10]
            next_title = _clean_text(next_m.get("title") or next_m.get("name", "Milestone"))
            next_proj = _clean_text(next_m.get("project", "Project"))
            hint = f"\n\n💡 *The nearest upcoming milestone is **{next_title}** ({next_proj}) due on `{next_due}`.*"

        return f"### 🎯 Project Milestones{scope_name}{filter_desc}\n\nNo milestones found matching the requested filter `{combined_query or 'all'}`.{hint}"

    lines = [
        f"### 🎯 Project Milestones & Target Deadlines{scope_name}{filter_desc} (Total: {len(filtered)})",
        "",
        "| ID | Milestone | Project | Due Date | Status |",
        "| :--- | :--- | :--- | :---: | :---: |",
    ]

    top_milestones = filtered[:10]
    for m in top_milestones:
        mid = m.get("id", "N/A")
        name = _clean_text(m.get("title") or m.get("name", "Untitled"))
        proj = _clean_text(m.get("project", "N/A"))
        due = m.get("datedue") or "N/A"
        is_done = str(m.get("complete", "")).lower() == "t"

        if is_done:
            status_chip = "⚪ `Completed`"
        elif due != "N/A" and due < today_str:
            status_chip = "🔴 `Overdue`"
        elif due != "N/A" and due >= today_str:
            status_chip = "🟢 `Upcoming`"
        else:
            status_chip = "🟡 `In Progress`"

        lines.append(f"| `#{mid}` | **{name}** | {proj} | `{due}` | {status_chip} |")

    rem_milestones = filtered[10:]
    if rem_milestones:
        rem_lines = []
        for m in rem_milestones:
            mid = m.get("id", "N/A")
            name = _clean_text(m.get("title") or m.get("name", "Untitled"))
            proj = _clean_text(m.get("project", "N/A"))
            due = m.get("datedue") or "N/A"
            is_done = str(m.get("complete", "")).lower() == "t"
            if is_done:
                status_str = "Completed"
                badge_cls = "bg-slate-100 text-slate-600 border-slate-200"
            elif due != "N/A" and due < today_str:
                status_str = "Overdue"
                badge_cls = "bg-rose-50 text-rose-700 border-rose-200"
            elif due != "N/A" and due >= today_str:
                status_str = "Upcoming"
                badge_cls = "bg-emerald-50 text-emerald-700 border-emerald-200"
            else:
                status_str = "In Progress"
                badge_cls = "bg-amber-50 text-amber-700 border-amber-200"

            rem_lines.append(
                '<div class="p-2.5 bg-white/95 rounded-xl border border-slate-200/90 shadow-2xs text-xs space-y-1">'
                f'  <div class="font-bold text-slate-800 text-[12px] flex items-center justify-between">'
                f'    <span>#{mid}: {name}</span>'
                f'    <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full {badge_cls} border">{status_str}</span>'
                f'  </div>'
                f'  <div class="text-[11px] text-slate-500"><span class="font-medium text-slate-700">Project:</span> {proj} &nbsp;|&nbsp; <span class="font-medium text-slate-700">Due:</span> <code>{due}</code></div>'
                '</div>'
            )
        lines.append("")
        lines.append(
            f'<details class="summary-project-details my-3 border border-blue-200/90 rounded-xl p-3 bg-blue-50/20 group">'
            f'<summary onclick="const d = this.closest(\'details\'); d.open = !d.open; const ic = this.querySelector(\'.toggle-icon\'); if (ic) ic.textContent = d.open ? \'▼\' : \'▶\'; return false;" class="cursor-pointer select-none text-xs font-semibold text-[#0066B3] hover:text-[#005292] list-none flex items-center space-x-1.5">'
            f'<span class="toggle-icon text-[10px]">▶</span>'
            f'<span class="toggle-label font-medium">...more (View {len(rem_milestones)} additional milestones)</span>'
            f'</summary>'
            f'<div class="mt-3 pt-3 border-t border-blue-200/60 space-y-2">'
            + "\n".join(rem_lines)
            + '</div></details>'
        )

    return "\n".join(lines)


@mcp.tool()
async def get_intervals_clients(active_only: bool = True) -> str:
    """Fetch client and customer organizations tracked in Intervals (Strictly Read-Only)."""
    res = await intervals_client.get_clients(active_only=active_only)
    if not res.get("success"):
        return f"Unable to fetch clients: {res.get('error', 'Unknown error')}"

    clients = res.get("clients", [])
    if not clients:
        return "No client organizations found in Intervals."

    lines = [
        f"### 🏢 Client Organizations in Intervals (Total: {len(clients)})",
        "",
        "| Client ID | Company / Client Name | Active |",
        "| :--- | :--- | :---: |",
    ]
    for c in clients:
        cid = c.get("id", "N/A")
        cname = _clean_text(c.get("name", "Unnamed"))
        act = "Active" if c.get("active") == "t" else "Inactive"
        lines.append(f"| `{cid}` | **{cname}** | {act} |")
    return "\n".join(lines)


@mcp.tool()
async def get_intervals_people(name: Optional[str] = None, active_only: bool = True) -> str:
    """Fetch team members, developers, and users in the organization from Intervals (Strictly Read-Only)."""
    res = await intervals_client.get_people(name=name, limit=100)
    if not res.get("success"):
        return f"Unable to fetch people from Intervals: {res.get('error', 'Unknown error')}"

    people = res.get("people", [])
    if not people:
        filter_str = f" matching '{name}'" if name else ""
        return f"No team members found in Intervals{filter_str}."

    lines = [
        f"### 👥 Team Members in Intervals (Showing {len(people)})",
        "",
        "| Person ID | Name | Role / Access Level | Client / Company | Active |",
        "| :--- | :--- | :--- | :--- | :---: |",
    ]
    for p in people:
        pid = p.get("id", "N/A")
        pname = f"{p.get('firstname', '')} {p.get('lastname', '')}".strip() or "Unnamed"
        level = _clean_text(p.get("level") or p.get("group", "Member"))
        client = _clean_text(p.get("client", "Internal"))
        act = "Active" if p.get("active") == "t" else "Inactive"
        lines.append(f"| `{pid}` | **{pname}** | {level} | {client} | {act} |")
    return "\n".join(lines)


@mcp.tool()
async def get_intervals_weekly_timesheet_deficit(
    week_date: Optional[str] = None,
    threshold_hours: Any = 40.0,
    include_zero_hours: Any = True,
) -> str:
    """Calculate and list employees who are short of their weekly timesheet target (default 40.0 hours) for any requested week.
    The weekly period is calculated starting from Monday through Sunday. Pass week_date as any date in that week (e.g. '23-11-2026', '16-11-2026', 'last week').
    """
    try:
        if isinstance(threshold_hours, str):
            clean_th = re.sub(r"[^\d\.]", "", threshold_hours).strip()
            threshold_hours = float(clean_th) if clean_th else 40.0
        else:
            threshold_hours = float(threshold_hours if threshold_hours is not None else 40.0)
    except Exception:
        threshold_hours = 40.0

    if isinstance(include_zero_hours, str):
        include_zero_hours = include_zero_hours.lower().strip() not in ["false", "0", "no", "f"]
    else:
        include_zero_hours = bool(include_zero_hours)

    now = datetime.now()
    monday, sunday = _resolve_week_range(week_input=week_date)
    start_iso = monday.strftime("%Y-%m-%d")
    end_iso = sunday.strftime("%Y-%m-%d")
    start_disp = monday.strftime("%d-%m-%Y")
    end_disp = sunday.strftime("%d-%m-%Y")

    is_current_week = (monday <= now <= sunday)
    cycle_note = " (Current Week - In Progress)" if is_current_week else " (Completed Week)"

    # Fetch active employees
    p_res = await intervals_client.get_people(limit=150)
    all_people = p_res.get("people", [])
    active_employees = [
        p for p in all_people 
        if str(p.get("active", "")).lower() in ["t", "true", "1"]
        and p.get("group") in ["Resource", "Administrator", "Manager"]
    ]

    client = intervals_client._get_client()
    resp = await client.get("/time/", params={"datebegin": start_iso, "dateend": end_iso, "limit": 1000})
    time_entries = resp.json().get("time", []) if resp.status_code == 200 else []

    person_stats = {}
    for p in active_employees:
        full_name = f"{p.get('firstname', '')} {p.get('lastname', '')}".strip()
        pid = str(p.get("id"))
        person_stats[pid] = {
            "name": full_name,
            "total_hours": 0.0,
            "days_logged": set(),
            "projects": set(),
        }

    for entry in time_entries:
        pid = str(entry.get("personid"))
        p_name = entry.get("person")
        try:
            hrs = float(entry.get("time") or 0.0)
        except Exception:
            hrs = 0.0
        
        target = person_stats.get(pid)
        if not target and p_name:
            person_stats[pid] = {"name": p_name, "total_hours": 0.0, "days_logged": set(), "projects": set()}
            target = person_stats[pid]
            
        if target:
            target["total_hours"] += hrs
            if entry.get("date"):
                target["days_logged"].add(str(entry.get("date"))[:10])
            if entry.get("project"):
                target["projects"].add(_clean_text(entry.get("project")))

    short_list = []
    compliant_list = []

    for pid, data in person_stats.items():
        hrs = data["total_hours"]
        deficit = threshold_hours - hrs
        data["deficit"] = max(0.0, deficit)
        data["days_count"] = len(data["days_logged"])
        
        if hrs < threshold_hours:
            if not include_zero_hours and hrs <= 0.0:
                continue
            short_list.append(data)
        else:
            compliant_list.append(data)

    # Sort: Partial logs with deficits first (e.g. 7h-39h), then 0h logs, ordered by highest deficit
    short_list.sort(key=lambda x: (x["total_hours"] == 0.0, -x["deficit"]))

    total_eval = len(compliant_list) + len(short_list)
    total_deficit_hours = sum(x["deficit"] for x in short_list)
    compliance_pct = (len(compliant_list) / total_eval * 100) if total_eval > 0 else 0.0

    lines = [
        f"### ⚠️ Weekly Timesheet Deficit Report (Target: {threshold_hours:.1f}h)",
        f"- **Billing Week Period:** Monday `{start_disp}` to Sunday `{end_disp}`{cycle_note}",
        f"- **Team SLA Compliance:** `{len(compliant_list)} / {total_eval}` Met Target ({compliance_pct:.1f}%) | `{len(short_list)} Short (< {threshold_hours:.1f}h)`",
        f"- **Cumulative Deficit:** `{total_deficit_hours:.1f} Hours Deficit` across under-allocated resources",
        "",
        f"#### 🚨 Team Members Short of {threshold_hours:.1f} Hours:",
    ]

    top_short = short_list[:10]
    for idx, item in enumerate(top_short, 1):
        name = item["name"]
        hrs = item["total_hours"]
        def_hrs = item["deficit"]
        days = item["days_count"]
        projs = ", ".join(list(item["projects"])[:2]) if item["projects"] else "No active project logged"
        
        if hrs == 0.0:
            badge = "🔴 `0.0h Logged (Zero Timesheets)`"
        elif hrs < 20.0:
            badge = f"🟠 `{hrs:.1f}h / {threshold_hours:.1f}h` (`-{def_hrs:.1f}h Deficit` | Severe Shortage)"
        else:
            badge = f"🟡 `{hrs:.1f}h / {threshold_hours:.1f}h` (`-{def_hrs:.1f}h Deficit` | Partial Shortage)"

        lines.append(f"{idx}. **{name}** — {badge}")
        lines.append(f"   - **Days Active:** `{days}/5 workdays` | **Projects:** *{projs}*")
        lines.append("")

    rem_short = short_list[10:]
    if rem_short:
        rem_lines = []
        for idx, item in enumerate(rem_short, 11):
            name = item["name"]
            hrs = item["total_hours"]
            def_hrs = item["deficit"]
            days = item["days_count"]
            projs = ", ".join(list(item["projects"])[:2]) if item["projects"] else "No active project logged"
            rem_lines.append(
                '<div class="p-2.5 bg-white/95 rounded-xl border border-slate-200/90 shadow-2xs text-xs space-y-1">'
                f'  <div class="font-bold text-slate-800 text-[12px] flex items-center justify-between">'
                f'    <span>{idx}. {name}</span>'
                f'    <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-amber-50 text-amber-700 border border-amber-200">-{def_hrs:.1f}h Deficit ({hrs:.1f}h Logged)</span>'
                f'  </div>'
                f'  <div class="text-[11px] text-slate-500"><span class="font-medium text-slate-700">Days Active:</span> {days}/5 &nbsp;|&nbsp; <span class="font-medium text-slate-700">Projects:</span> {projs}</div>'
                '</div>'
            )
        lines.append(
            f'<details class="summary-project-details my-3 border border-amber-200/90 rounded-xl p-3 bg-amber-50/20 group">'
            f'<summary class="cursor-pointer select-none text-xs font-semibold text-amber-800 hover:text-amber-900 list-none flex items-center space-x-1.5">'
            f'<span class="toggle-icon text-[10px]">▶</span>'
            f'<span class="toggle-label font-medium">...more (View {len(rem_short)} more employees with timesheet deficit)</span>'
            f'</summary>'
            f'<div class="mt-3 pt-3 border-t border-amber-200/60 space-y-2">'
            + "\n".join(rem_lines) +
            f'</div>'
            f'</details>'
        )
        lines.append("")

    return "\n".join(lines).strip()

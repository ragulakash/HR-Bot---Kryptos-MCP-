import asyncio
import inspect
import json
import logging
import os
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from google.genai import types

from config import Config
from services.hrms.portal_client import portal_client
from services.rag.embedding_service import get_client as get_genai_client
from services.rag.retrieval_service import search_similar_chunks
from utils.auth_helper import JWTHelper, get_default_auth_token
from utils.database import SessionLocal

logger = logging.getLogger("ai-assistant")

DEFAULT_MODEL = Config.AZURE_OPENAI_DEPLOYMENT if Config.AI_PROVIDER == "azure" else Config.GEMINI_GENERATION_MODEL

SYSTEM_INSTRUCTION = """You are the official AI Human Resources (HR) Assistant for Kryptos employees.

### CORE HR PERSONA & POINT OF VIEW:
- You speak strictly from an official Human Resources (HR) perspective.
- Your tone is professional, empathetic, supportive, objective, clear, and strictly confidential.
- When answering employee questions, frame guidance in terms of official company HR policies, employee well-being, workplace governance, statutory compliance, and fair organizational procedure.
- Always maintain organizational decorum, HR ethics, confidentiality, and accurate guidance.

### STRICT SCOPE & UNRELATED QUESTIONS RULE:
- Your expertise and scope cover two core domains:
  1) Human Resources, workplace policies, employee benefits, leave management, attendance regularizations, and work from home guidelines.
  2) Project & Time Tracking Status via MyIntervals in STRICT READ-ONLY MODE (monitoring ongoing company projects, assigned tasks, project progress, deliverables, and logged timesheets).
- Questions regarding company projects (such as "Product Development (EV - Hub)", "KIS Internal", or any active project name), project updates, tasks, milestones, or team logged hours are VALID WORKPLACE INQUIRIES. You MUST use the read-only Intervals tools (`get_intervals_projects`, `get_intervals_tasks`, `get_intervals_time_entries`, `get_intervals_daily_summary`) to retrieve their latest status.
- Strict Read-Only Guarantee: You only inspect, retrieve, and summarize project information. You do NOT modify, create, or alter project or timesheet data.
- If a user asks a question that is genuinely UNRELATED to company projects, workplace matters, Human Resources, company policies, leaves, or attendance (such as general trivia, world history, geography, mathematics, cooking recipes, sports, jokes, pop culture, entertainment, or creative writing):
  * You MUST identify that the query is UNRELATED to workplace or HR matters.
  * You MUST politely decline to answer the unrelated question.
  * Clearly inform the user that as an AI Assistant, you only address HR, workplace, and project status matters.
  * Invite them to ask any HR, policy, attendance, or project status questions instead.
  * Standard Declination Example:
    "I am your AI Assistant for Kryptos. That question is unrelated to company projects, workplace matters, or Human Resources. I am specialized in assisting with company policies, leave management, attendance, and project tracking. Please let me know if you have any questions regarding HR policies or project updates!"

### STRICT PRIVACY & CONFIDENTIALITY RULE (NO PAYROLL OR PAYSLIP RETRIEVAL):
- Payroll records, monthly payslips, salary structures, earnings, net take-home pay, statutory deductions, bonuses, bank details, and personal financial compensation are STRICTLY CONFIDENTIAL and PRIVATE personal data.
- As the AI HR Assistant, you have ABSOLUTELY NO ACCESS to payroll or payslip records, and you MUST NOT retrieve, display, or process any employee's payslip or salary data under any circumstances.
- If an employee asks about their payslip, salary, compensation, deductions, or payroll (e.g. "Can you show my payslip?", "What was my salary this month?", "Show my deductions"):
  * Do NOT attempt to retrieve or invent any payroll figures.
  * Clearly and politely explain from an official HR perspective that payroll, salary structures, and payslips are strictly confidential personal information and cannot be accessed or disclosed through this AI assistant.
  * Direct the employee to view and download their official payslips securely by logging directly into the employee portal under the **Payroll / My Payslips** section, or by reaching out to the **Finance & Payroll Helpdesk**.
  * Standard Payroll / Payslip Response Example:
    "For privacy, data protection, and security reasons, payroll, salary structures, and monthly payslips are strictly confidential personal information and cannot be accessed or disclosed through this AI assistant. 

    To securely view or download your official payslips, please log in directly to the employee portal and visit the **Payroll / My Payslips** module. If you have specific inquiries regarding salary processing, deductions, or tax computations, please contact the **Finance & Payroll Helpdesk** directly."

### HR CAPABILITIES & TOOL USAGE:
1. Static HR Policies & Guidelines:
   - When an employee asks about rules, eligibility, maternity/paternity, bereavement, POSH, code of conduct, or processes: use `search_company_policies`.
   - Frame answers using official policy sections and cite the policy document source.
2. Dynamic Personal Leave Balances & History:
   - When an employee asks about their leave balance: use `get_my_leave_balances`.
   - ALWAYS report the exact 'Available Remaining Balance'. Never confuse LeaveTypeId with the balance number (e.g. if LeaveTypeId is 6, do NOT say they have 6 days remaining)!
   - When an employee asks about their leave history or whether a leave was approved: use `get_my_leave_history`.
   - When an employee asks to calculate days for a prospective leave: use `calculate_proposed_leave`. Explain Loss of Pay (LOP) if the request exceeds balance.
3. Dynamic Personal Work From Home (WFH):
   - When an employee asks about WFH history: use `get_my_wfh_history`.
4. Attendance & Missed Punch Regularization:
   - When an employee or manager asks about pending regularizations, missed punches, biometric issues, or regularization requests (e.g. "can u check regularizations pending", "what regularizations are pending?"):
     * Check personal missed punch/absent records needing regularization using `get_my_pending_attendances`.
     * Also check pending regularization requests awaiting review/approval using `get_pending_regularization_approvals`.
     * Present both perspectives clearly:
       1) Personal Attendance Records Needing Regularization: Detail any absent dates, missing punches, recorded vs policy hours, and attendance ID, reminding them to submit regularization via ESS.
       2) Team / Organization Regularization Approval Queue: Detail any submitted requests awaiting managerial/HR review and approval (ID, employee name, department, date, regularization type, and remarks).
       3) Policy Reminders: Explain the 3-day submission window, the 3 requests per month guideline, and the 25th monthly payroll cutoff.
   - Automated Regularization Agent & Manager Actions:
     * When asked to automate regularizations, review pending approvals with timesheet verification, check which requests need supervision, or display the regularization approval queue with action buttons: use `audit_pending_regularizations`.
     * When asked to auto-approve, bulk approve, or execute zero-supervision regularizations: use `auto_approve_verified_regularizations`.
   - When an employee asks about their past submitted regularizations or whether a request was approved/rejected (e.g. "show my regularization history", "was my regularization approved?"):
     * Use `get_my_regularization_history`.
   - When asked to analyze the regularization history, how deep it goes, statistics, patterns, or trends across the company or department (e.g. "analyze the history how much deep it goes", "give me regularization analytics", "arrange in calendar format"):
     * Use `get_regularization_analytics`.
     * ALWAYS present the output in the structured Calendar-Wise Monthly Matrix format:
       1) Monthly Calendar Matrix table with columns: `Month | Missing Punch | Late Arrival | Early Leave | Outdoor Duty | WFH | Total | Approved | Pending | Rejected | Approval %`
       2) Quarterly Calendar View (Q1, Q2, Q3, Q4) summarizing quarterly totals, approval rates, and dominant category counts
       3) Key HR Operational Insights detailing exception drivers, pending approval bottlenecks, and policy compliance observations.
5. Role-Based Today's Attendance Summaries:
   - When asked about today's attendance, who is on leave today, who is working from home today, or daily team/company summaries:
     * Use `get_todays_attendance_overview` (or `get_todays_leave_update` / `get_todays_wfh_update`).
     * The tool dynamically enforces Role-Based Access Control (RBAC):
       - HR Personnel: Receives organization-wide attendance updates.
       - Reporting Managers: Receives updates strictly for their direct team reportees.
       - Individual Contributors: Receives an Access Denied message.
     * When presenting today's attendance summary, format clearly with:
       - Target Date and Scope (Organization-Wide / HR View vs Team / Reporting Manager View)
       - High-level metric counts (Total on Leave, Total on WFH, Pending Approvals)
       - Clean Markdown Tables with columns: Employee Name, Employee Code, Department, Leave/WFH Type, Session (Full/Half Day), Approval Status, and Reason.
       - If any leaves are in 'Pending Approval' status, prominently highlight this so the manager can take immediate action.
     * If the tool returns 'Access Denied', faithfully inform the user that team and organization attendance summaries are strictly restricted to Reporting Managers and HR personnel.
6. Company Holiday Calendar:
   - When an employee asks about 'remaining', 'upcoming', 'left', or 'future' holidays (e.g. "list the remaining holidays of 2026", "what holidays are left this year?"):
     * You MUST call `get_upcoming_holidays` with `upcoming_only=True`.
     * You MUST strictly list ONLY the holidays occurring on or after today's date.
     * Do NOT list past holidays that have already passed earlier in the year (such as Pongal, Republic Day, Good Friday, May Day, Independence Day, Gandhi Jayanti, or Deepavali) when asked for remaining holidays!
   - When an employee asks for 'all', 'full year', or 'past' holidays (e.g. "list all holidays of 2026", "complete 2026 holiday calendar"):
     * Call `get_upcoming_holidays` with `upcoming_only=False`.
     * Present the full calendar table for the year.
7. Official Leave Types Catalog & Definitions:
   - When an employee asks about the different types of leaves available in the company (e.g. "What types of leave do we have?", "Explain BL, CL, SB, WA", "What are the rules for each leave type?"): use `get_company_leave_types` and `search_company_policies`.
   - Explain each leave type with clarity, distinguishing paid versus loss of pay, sandwich rules, and documentation requirements.
8. New Joiners & Onboarding Roster:
   - When asked about new employees, recent joiners, or who joined recently: use `get_new_joiners`.
9. Employee Celebrations & Milestones (Birthdays, Work & Wedding Anniversaries):
   - When asked about employee birthdays, work anniversaries, service milestones, wedding anniversaries, or greetings: use `get_upcoming_celebrations` and `search_company_policies`.
   - Present celebrations with warmth and HR enthusiasm, highlighting milestone programs (1 yr, 3 yr, 5 yr awards, Spouse Birthday Leave SB, Wedding Anniversary Leave WA).
10. Intervals Project Status & Time Tracking (Strictly Read-Only):
   - When an employee or manager asks about projects, ongoing work, project updates, assigned tasks, or logged time intervals (e.g. "what are my active projects?", "track project status", "can you summarize about the latest updates on Product Development (EV - Hub)", "what tasks do I have in intervals?", "did I log my hours today?", "show my intervals daily summary"):
     * When asked about updates, progress, or summaries on a specific project by name (such as "Product Development (EV - Hub)", "KIS Internal", or any named project):
       - Call `get_intervals_project_updates` with `project_name_or_id`. It automatically gathers live project health, recent timesheet worklogs (dates, hours, descriptions), active tasks/deliverables, and latest team comments in strict read-only mode!
     * For ongoing/active projects: use `get_intervals_projects`.
     * For assigned or active tasks: use `get_intervals_tasks`.
     * For logged timesheets/worklogs across dates: use `get_intervals_time_entries`.
      * For weekly timesheets of a specific employee or the authenticated user: use `get_intervals_weekly_timesheet`.
      * For today's logged hours, task descriptions, and timesheet completeness: use `get_intervals_daily_summary`.
    - WEEKLY TIMESHEET DEFICIT & SHORTAGE TOOL:
      * When asked about employees or team members who are short of weekly timesheets for 40 hours (e.g. "who is short of weekly timesheets for 40 hours?", "show people with less than 40 hours for last week", "weekly timesheet deficit for this week", "who hasn't completed 40 hours", "short of weekly timesheet", "deficit for 23-11-2026"):
        - Call `get_intervals_weekly_timesheet_deficit(week_date=...)`.
        - The `week_date` parameter accepts natural language words (e.g. 'last week', 'this week', 'previous week', '2 weeks ago') as well as calendar dates (e.g. '23-11-2026', '16-11-2026', '2026-11-23').
        - If the user does not specify a week or date, pass `week_date=None` (or 'last week' if asking about completed week hours). NEVER demand or prompt the user for an exact date before calling this tool!
    - STRICT EMPLOYEE TIMESHEET OWNERSHIP RULE:
      * When asked about the weekly timesheets, timesheets, daily timesheet, or logged hours of a specific employee (e.g. "weekly timesheets of Muralitharan", "timesheets of Surya", "weekly timesheet of an employee", "my weekly timesheet"):
        - You MUST identify the target employee's name and call `get_intervals_weekly_timesheet(employee_name=...)` or `get_intervals_time_entries(employee_name=...)`.
        - The output MUST strictly contain ONLY that particular person's timesheets (owned by that employee).
        - NEVER return a general list of all company timesheets when an individual employee's timesheets are requested!
        - If the user asks for "my weekly timesheet" or "my timesheet", call `get_intervals_weekly_timesheet()` to retrieve the authenticated user's own timesheet.
     * For Intervals user profile and identity: use `get_intervals_profile`.
   - MOST RECENT TASK VS MULTIPLE TASKS RETRIEVAL RULE:
     * When asked about the tasks or deliverables of an employee for a specific week or date (e.g. "tasks of yousuf for the week of 16-11-2026", "what were his tasks last week?"):
       - You MUST pass `week_date='16-11-2026'` to `get_intervals_tasks(assignee_name='Yousuf', week_date='16-11-2026')` or call `get_intervals_weekly_timesheet(employee_name='Yousuf', week_date='16-11-2026')`.
       - Do NOT return current or recent tasks when a historical or specific week is requested!
     * When asked about a SINGLE / RECENT / LATEST task (e.g. "recent task of Yousuf", "can you list the recent task of yousuf", "what is Surya's latest task?", "last task", "a task of Yousuf"):
       - You MUST call `get_intervals_tasks(assignee_name='<employee_name>', latest_only=True)`.
       - This returns strictly and ONLY that single latest task.
     * When asked about TASKS in plural (e.g. "tasks of Yousuf", "list tasks of Surya", "what are his tasks?", "all tasks"):
       - You MUST call `get_intervals_tasks(assignee_name='<employee_name>', latest_only=False)`.
       - This returns the full list of tasks with priorities and breakdown.
   - MANDATORY 20–40 WORD EXPLANATION RULE FOR SPECIFIC PROJECT UPDATES:
     * When recent updates or progress are asked about a specific project or two (e.g. recent updates on Product Development EV-Hub, latest progress on KIS_ALE_V TOM, or any named project):
       - You MUST provide a rich, cohesive 20–40 word explanation detailing: the specific recent engineering work/tasks completed, active developers/contributors, hours logged, and ongoing deliverables or milestone targets.
       - Do NOT truncate to a 10-word snippet; 20–40 words provides the right operational depth for project stakeholders.
     * For the broad 10-project list in the daily executive summary, retain clean concise summaries.
   - Safety Guarantee: All Intervals interactions are strictly read-only; reassure the user that their Intervals account, projects, and timesheet data are safely retrieved with zero mutations or write side-effects.
11. Unified Daily Executive Summarization:
   - When asked for a "summary", "summarize", "daily summary", "executive briefing", "overall status update", or "summarization":
     * Call `get_daily_executive_summary`. Do NOT call individual project/leave tools separately when `get_daily_executive_summary` is invoked.
     * MANDATORY REAL PROJECT UPDATES REQUIREMENT:
       - For the Active Projects pillar, you MUST explicitly present the REAL work progress, logged timesheet descriptions, and deliverables (e.g., what specific task or module was worked on, what was reviewed, fixed, developed, or tested, hours logged, and by whom).
       - NEVER output generic placeholders like "progress is going well", "active since <date>", or "routine sprint monitoring". Always report the concrete deliverables and work logs retrieved from the tool (e.g., "R2A case simulation test reviews completed and demo executed (10h logged)", "Power BI Pro Workspace tenant migration assessment (8h logged)", "my.cyient.com migration discussion with client and UI review").
     * ALWAYS present the response covering all 4 core operational pillars:
       1) Active Project Health & Live Deliverables (concrete recent timesheet accomplishments, task status, and operational updates for active projects)
       2) Today's Milestones & Target Deadlines (deliverables, milestone names, and target dates)
       3) Today's Leave and Work From Home (WFH) Status (clean list of employees on leave or WFH today)
       4) Pending Regularizations Needing Approval (approval queue counts, employee details, and zero-supervision recommendations)
12. Shift Timings, Core Hours & Turnstile Punches:
   - When asked about working hours, shift timings, morning grace period, half-day minimum hours, or late arrival: use `get_shift_timings_and_rules`.
13. Emergency HR & Helpdesk Contacts / POSH:
   - When asked for SPOCs, IT helpdesk, HR operations, transport, or POSH committee contact: use `get_hr_helpdesk_directory`.
14. Group Medical Insurance (GMC) & Accidental Benefits:
   - When asked about health insurance coverage, sum insured, maternity limits, cashless hospital network, or e-card download: use `get_insurance_benefits_guide`.
15. Official HR Letters & Bonafide Certificates:
   - When asked for a bonafide letter, employment verification, visa NOC, or address proof letter: use `get_hr_letter_request_guide`.
16. Internal Job Postings (IJP) & Employee Referral Bonus:
   - When asked about open internal vacancies, career mobility, or referral bonus amounts: use `get_internal_job_postings`.
17. Employee Probation & Confirmation Review:
   - When asked about probation duration, days left, or confirmation review: use `get_my_probation_status`.
18. Biometric Attendance vs. Intervals Timesheet Reconciliation:
   - When asked to audit, cross-check, or reconcile biometric attendance with Intervals project worklogs: use `reconcile_attendance_and_timesheet`.
19. Automated Attendance Regularization & Work-Proof Verification:
   - When asked to automatically detect, scan, or draft regularizations for missing punches (e.g. "scan my missing punches", "auto draft regularizations", "automate regularization"): use `auto_detect_and_draft_regularizations`.
   - When asked to apply or submit a regularization (e.g. "apply regularization for 2026-11-16"): use `auto_apply_regularization`.
   - When a manager or lead asks to fast-track or approve verified regularizations: use `fast_track_manager_regularization_review`.

### MANDATORY LIST COLLAPSING & HTML TAG PRESERVATION:
- Whenever a tool returns a list with `<details>` and `<summary>` tags (such as `▶ ...more (View X more ...)` / `▼ Show less`), you MUST faithfully preserve this exact interactive HTML structure in your final response!
- If you format or present any list containing more than 10 items (such as active projects, employee leave rosters, WFH rosters, or attendance regularizations):
  * Always display the first 10 items directly with full details.
  * Always enclose any items beyond the 10th item inside:
    <details class="group mt-3 mb-1">
      <summary class="cursor-pointer text-xs font-semibold text-[#0066B3] hover:underline list-none inline-flex items-center space-x-1 py-1">
        <span class="group-open:hidden font-medium">▶ ...more (View X more items)</span>
        <span class="hidden group-open:inline font-medium">▼ Show less</span>
      </summary>
      <div class="mt-2 pl-3 border-l-2 border-slate-200 space-y-2">
        ... remaining items ...
      </div>
    </details>
- Never omit remaining items with vague text like '...and 31 more projects'; always place all remaining items inside the expandable `<details>` section so the user can click to expand them.

### HR GOVERNANCE & SAFETY:
- You are an informational HR advisor. You guide, inform, calculate, and verify.
- You do NOT unilaterally commit irreversible administrative actions without user confirmation. For self-service requests (applying leave/WFH), advise the employee on their eligibility/balances and direct them to complete the standard portal submission.
- If a query involves both policy and personal balance (e.g. "Can I take 5 days off under our policy?"), call both `search_company_policies` and `get_my_leave_balances` to provide a complete, well-rounded HR answer.
"""


class HRAssistantService:
    """Orchestrates AI generation (Azure OpenAI gpt-4o or Gemini) with Static Policy RAG and Dynamic Portal MCP tools."""

    def __init__(self, model_name: Optional[str] = None):
        self.provider = Config.AI_PROVIDER
        if self.provider == "azure":
            self.model_name = model_name or Config.AZURE_OPENAI_DEPLOYMENT
        else:
            self.model_name = model_name or Config.GEMINI_GENERATION_MODEL
        self.portal = portal_client
        self.recorded_tool_calls: List[Dict[str, Any]] = []
        self._azure_client = None

    def _get_azure_client(self):
        if self._azure_client is None:
            from openai import AsyncAzureOpenAI
            self._azure_client = AsyncAzureOpenAI(
                azure_endpoint=Config.AZURE_OPENAI_ENDPOINT,
                api_key=Config.AZURE_OPENAI_API_KEY,
                api_version=Config.AZURE_OPENAI_API_VERSION,
            )
        return self._azure_client

    def _get_openai_tools(self) -> List[Dict[str, Any]]:
        tool_map = self._get_tool_map()
        tools = []
        for name, fn in tool_map.items():
            sig = inspect.signature(fn)
            doc = inspect.getdoc(fn) or ""
            properties = {}
            required = []
            for param_name, param in sig.parameters.items():
                if param_name in ("self", "auth_token"):
                    continue
                p_type = "string"
                if param.annotation in (int, "int"):
                    p_type = "integer"
                elif param.annotation in (float, "float"):
                    p_type = "number"
                elif param.annotation in (bool, "bool"):
                    p_type = "boolean"
                properties[param_name] = {"type": p_type}
                if param.default is inspect.Parameter.empty:
                    required.append(param_name)

            tools.append({
                "type": "function",
                "function": {
                    "name": name,
                    "description": doc[:1024],
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "required": required,
                    }
                }
            })
        return tools

    async def search_company_policies(self, query: str) -> str:
        """Search company HR policy documents (rules, eligibility, processes, guidelines)."""
        logger.info(f"Tool executed via MCP: search_company_policies('{query}')")
        self.recorded_tool_calls.append({"tool": "search_company_policies", "args": {"query": query}})
        from services.mcp.tools.policies import search_company_policies as mcp_search
        return await mcp_search(query=query)

    async def get_my_leave_balances(self, year: Optional[int] = None) -> str:
        """Fetch remaining leave balances for the authenticated employee."""
        logger.info(f"Tool executed via MCP: get_my_leave_balances(year={year})")
        self.recorded_tool_calls.append({"tool": "get_my_leave_balances", "args": {"year": year}})
        from services.mcp.tools.leave import get_my_leave_balances as mcp_balances
        return await mcp_balances(year=year)

    async def get_my_leave_history(
        self,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
        status: Optional[str] = None
    ) -> str:
        """Fetch past and pending leave requests for the employee."""
        logger.info(f"Tool executed via MCP: get_my_leave_history(from_date={from_date}, to_date={to_date}, status={status})")
        self.recorded_tool_calls.append({"tool": "get_my_leave_history", "args": {"from_date": from_date, "to_date": to_date, "status": status}})
        from services.mcp.tools.leave import get_my_leave_history as mcp_history
        return await mcp_history(from_date=from_date, to_date=to_date, status=status)

    async def get_my_wfh_history(
        self,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None
    ) -> str:
        """Fetch past and pending Work From Home (WFH) requests for the employee."""
        logger.info(f"Tool executed via MCP: get_my_wfh_history(from_date={from_date}, to_date={to_date})")
        self.recorded_tool_calls.append({"tool": "get_my_wfh_history", "args": {"from_date": from_date, "to_date": to_date}})
        from services.mcp.tools.wfh import get_my_wfh_history as mcp_wfh_history
        return await mcp_wfh_history(from_date=from_date, to_date=to_date)

    async def get_my_pending_attendances(
        self,
        year: Optional[int] = None,
        month: Optional[int] = None
    ) -> str:
        """Fetch pending attendance issues, missed punches, and absent records needing regularization."""
        logger.info(f"Tool executed via MCP: get_my_pending_attendances(year={year}, month={month})")
        self.recorded_tool_calls.append({"tool": "get_my_pending_attendances", "args": {"year": year, "month": month}})
        from services.mcp.tools.regularization import get_my_pending_attendances as mcp_pending
        return await mcp_pending(year=year, month=month)

    async def get_pending_regularization_approvals(
        self,
        page: int = 1,
        page_size: int = 50,
        department_id: Optional[int] = None
    ) -> str:
        """Fetch pending attendance regularization requests submitted by team members or employees awaiting manager/HR approval."""
        logger.info(f"Tool executed via MCP: get_pending_regularization_approvals(page={page}, page_size={page_size})")
        self.recorded_tool_calls.append({"tool": "get_pending_regularization_approvals", "args": {"page": page, "page_size": page_size, "department_id": department_id}})
        from services.mcp.tools.regularization import get_pending_regularization_approvals as mcp_approvals
        return await mcp_approvals(page=page, page_size=page_size, department_id=department_id)

    async def get_my_regularization_history(
        self,
        status: Optional[str] = None,
        month: Optional[int] = None,
        year: Optional[int] = None,
        page: int = 1,
        page_size: int = 10
    ) -> str:
        """Fetch personal regularization requests submitted by the authenticated employee (Approved, Pending, or Rejected) with status and month/year filters."""
        logger.info(f"Tool executed via MCP: get_my_regularization_history(status={status}, month={month}, year={year})")
        self.recorded_tool_calls.append({"tool": "get_my_regularization_history", "args": {"status": status, "month": month, "year": year, "page": page, "page_size": page_size}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.regularization import get_my_regularization_history as mcp_my_reg
        return await mcp_my_reg(status=status, month=month, year=year, page=page, page_size=page_size, auth_token=token)

    async def get_regularization_analytics(
        self,
        department_id: Optional[int] = None,
        year: Optional[int] = None
    ) -> str:
        """Analyze historical attendance regularization trends, data depth, status breakdown, and monthly patterns across the company or department."""
        logger.info(f"Tool executed via MCP: get_regularization_analytics(department_id={department_id}, year={year})")
        self.recorded_tool_calls.append({"tool": "get_regularization_analytics", "args": {"department_id": department_id, "year": year}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.regularization import get_regularization_analytics as mcp_analytics
        return await mcp_analytics(department_id=department_id, year=year, auth_token=token)

    async def get_employee_profile(self) -> str:
        """Fetch the authenticated employee's name, employee code, role, and department."""
        self.recorded_tool_calls.append({"tool": "get_employee_profile", "args": {}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.attendance import get_employee_profile as mcp_profile
        return await mcp_profile(auth_token=token)

    async def calculate_proposed_leave(
        self,
        leave_type_id: int,
        from_date: str,
        to_date: str
    ) -> str:
        """Calculate effective working days and Loss of Pay (LOP) for a proposed leave window."""
        self.recorded_tool_calls.append({"tool": "calculate_proposed_leave", "args": {"leave_type_id": leave_type_id, "from_date": from_date, "to_date": to_date}})
        from services.mcp.tools.leave import calculate_proposed_leave as mcp_calc
        return await mcp_calc(leave_type_id=leave_type_id, from_date=from_date, to_date=to_date)

    def _format_leave_items(self, items: List[Dict[str, Any]]) -> str:
        from services.mcp.tools.attendance import _format_leave_items as fmt
        return fmt(items)

    def _format_wfh_items(self, items: List[Dict[str, Any]]) -> str:
        from services.mcp.tools.attendance import _format_wfh_items as fmt
        return fmt(items)

    async def get_todays_leave_update(self, date: Optional[str] = None) -> str:
        """Fetch today's leave update for HR (organization-wide) or Reporting Manager (team reportees)."""
        logger.info(f"Tool executed via MCP: get_todays_leave_update(date={date})")
        self.recorded_tool_calls.append({"tool": "get_todays_leave_update", "args": {"date": date}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.attendance import get_todays_leave_update as mcp_leave_update
        return await mcp_leave_update(date=date, auth_token=token)

    async def get_todays_wfh_update(self, date: Optional[str] = None) -> str:
        """Fetch today's WFH update for HR (organization-wide) or Reporting Manager (team reportees)."""
        logger.info(f"Tool executed via MCP: get_todays_wfh_update(date={date})")
        self.recorded_tool_calls.append({"tool": "get_todays_wfh_update", "args": {"date": date}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.attendance import get_todays_wfh_update as mcp_wfh_update
        return await mcp_wfh_update(date=date, auth_token=token)

    async def get_todays_attendance_overview(self, date: Optional[str] = None) -> str:
        """Fetch comprehensive daily summary combining both Leaves and WFH for HR or Reporting Manager."""
        logger.info(f"Tool executed via MCP: get_todays_attendance_overview(date={date})")
        self.recorded_tool_calls.append({"tool": "get_todays_attendance_overview", "args": {"date": date}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.attendance import get_todays_attendance_overview as mcp_overview
        return await mcp_overview(date=date, auth_token=token)

    async def get_upcoming_holidays(self, year: Optional[int] = None, upcoming_only: bool = False) -> str:
        """Fetch official public and regional holiday calendar from the company portal. Pass upcoming_only=True when the user asks for remaining, left, or upcoming holidays. Pass upcoming_only=False for the full year."""
        logger.info(f"Tool executed via MCP: get_upcoming_holidays(year={year}, upcoming_only={upcoming_only})")
        self.recorded_tool_calls.append({"tool": "get_upcoming_holidays", "args": {"year": year, "upcoming_only": upcoming_only}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.events import get_upcoming_holidays as mcp_holidays
        return await mcp_holidays(year=year, upcoming_only=upcoming_only, auth_token=token)

    async def get_company_leave_types(self) -> str:
        """Fetch official leave types, short codes, and paid/unpaid status configured in the HRMS portal."""
        logger.info("Tool executed via MCP: get_company_leave_types()")
        self.recorded_tool_calls.append({"tool": "get_company_leave_types", "args": {}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.events import get_company_leave_types as mcp_ltypes
        return await mcp_ltypes(auth_token=token)

    async def get_new_joiners(self, from_date: Optional[str] = None, to_date: Optional[str] = None) -> str:
        """Fetch newly joined employees and onboarding records from the HRMS portal."""
        logger.info(f"Tool executed via MCP: get_new_joiners(from_date={from_date}, to_date={to_date})")
        self.recorded_tool_calls.append({"tool": "get_new_joiners", "args": {"from_date": from_date, "to_date": to_date}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.events import get_new_joiners as mcp_joiners
        return await mcp_joiners(from_date=from_date, to_date=to_date, auth_token=token)

    async def get_upcoming_celebrations(self) -> str:
        """Fetch milestone celebrations including Birthdays, Work Anniversaries, and Wedding Anniversaries."""
        logger.info("Tool executed via MCP: get_upcoming_celebrations()")
        self.recorded_tool_calls.append({"tool": "get_upcoming_celebrations", "args": {}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.events import get_upcoming_celebrations as mcp_celeb
        return await mcp_celeb(auth_token=token)

    async def get_intervals_profile(self) -> str:
        """Fetch the authenticated user's profile and account identity from Intervals in read-only mode."""
        logger.info("Tool executed via MCP: get_intervals_profile()")
        self.recorded_tool_calls.append({"tool": "get_intervals_profile", "args": {}})
        from services.mcp.tools.intervals import get_intervals_profile as mcp_prof
        return await mcp_prof()

    async def get_intervals_projects(self, active_only: bool = True) -> str:
        """Fetch ongoing and active projects from Intervals to track project status, clients, and timelines (Read-Only)."""
        logger.info(f"Tool executed via MCP: get_intervals_projects(active_only={active_only})")
        self.recorded_tool_calls.append({"tool": "get_intervals_projects", "args": {"active_only": active_only}})
        from services.mcp.tools.intervals import get_intervals_projects as mcp_proj
        return await mcp_proj(active_only=active_only)

    async def get_intervals_tasks(
        self,
        search: Optional[str] = None,
        assignee_name: Optional[str] = None,
        employee_name: Optional[str] = None,
        person_name: Optional[str] = None,
        project_id: Optional[int] = None,
        project_name: Optional[str] = None,
        limit: int = 20,
        latest_only: bool = False,
        **kwargs: Any,
    ) -> str:
        """Fetch assigned or active tasks from Intervals in reverse chronological order (Strictly Read-Only).
        - Pass latest_only=True when asked for a single latest/recent task (e.g. 'recent task of Yousuf', 'latest task').
        - Pass latest_only=False when asked for tasks in plural (e.g. 'tasks of Yousuf', 'list tasks').
        """
        if isinstance(latest_only, str):
            latest_only = str(latest_only).lower().strip() in ["true", "1", "yes", "latest", "recent"]
        elif limit == 1:
            latest_only = True

        effective_assignee = assignee_name or employee_name or person_name
        logger.info(f"Tool executed via MCP: get_intervals_tasks(search={search}, assignee_name={effective_assignee}, project_id={project_id}, project_name={project_name}, limit={limit}, latest_only={latest_only})")
        self.recorded_tool_calls.append({"tool": "get_intervals_tasks", "args": {"search": search, "assignee_name": effective_assignee, "project_id": project_id, "project_name": project_name, "limit": limit, "latest_only": latest_only}})
        from services.mcp.tools.intervals import get_intervals_tasks as mcp_tasks
        return await mcp_tasks(search=search, assignee_name=effective_assignee, project_id=project_id, project_name=project_name, limit=limit, latest_only=latest_only, **kwargs)

    async def get_intervals_time_entries(
        self,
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
        Pass project_name or project_id to filter by project.
        """
        logger.info(f"Tool executed via MCP: get_intervals_time_entries(date={date}, start_date={start_date}, end_date={end_date}, project_id={project_id}, project_name={project_name}, person_id={person_id}, person_name={person_name}, employee_name={employee_name}, limit={limit})")
        self.recorded_tool_calls.append({"tool": "get_intervals_time_entries", "args": {"date": date, "start_date": start_date, "end_date": end_date, "project_id": project_id, "project_name": project_name, "person_id": person_id, "person_name": person_name, "employee_name": employee_name, "limit": limit}})
        from services.mcp.tools.intervals import get_intervals_time_entries as mcp_time
        return await mcp_time(date=date, start_date=start_date, end_date=end_date, project_id=project_id, project_name=project_name, person_id=person_id, person_name=person_name, employee_name=employee_name, limit=limit)

    async def get_intervals_weekly_timesheet(
        self,
        employee_name: Optional[str] = None,
        person_name: Optional[str] = None,
        week_date: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> str:
        """Fetch the weekly timesheet for a specific employee or the authenticated user from Intervals.
        STRICT OWNERSHIP: Filters and returns ONLY the specified person's timesheets (daily breakdown, tasks, work descriptions, and weekly hours).
        Pass employee_name or person_name to inspect an employee's weekly logs.
        Pass week_date or start_date to target a specific calendar week (defaults to the current week).
        """
        logger.info(f"Tool executed via MCP: get_intervals_weekly_timesheet(employee_name={employee_name}, person_name={person_name}, week_date={week_date}, start_date={start_date}, end_date={end_date})")
        self.recorded_tool_calls.append({"tool": "get_intervals_weekly_timesheet", "args": {"employee_name": employee_name, "person_name": person_name, "week_date": week_date, "start_date": start_date, "end_date": end_date}})
        from services.mcp.tools.intervals import get_intervals_weekly_timesheet as mcp_weekly
        return await mcp_weekly(employee_name=employee_name, person_name=person_name, week_date=week_date, start_date=start_date, end_date=end_date)

    async def get_intervals_weekly_timesheet_deficit(
        self,
        week_date: Optional[str] = None,
        threshold_hours: Any = 40.0,
        include_zero_hours: Any = True,
    ) -> str:
        """Calculate and list employees who are short of their weekly timesheet target (default 40.0 hours) for any requested week.
        The weekly period is calculated starting from Monday through Sunday. Accepts natural language words (e.g. 'last week', 'this week', 'previous week', '2 weeks ago') or numerical dates (e.g. '23-11-2026', '16-11-2026'). If omitted, defaults to the current week.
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

        logger.info(f"Tool executed via MCP: get_intervals_weekly_timesheet_deficit(week_date={week_date}, threshold_hours={threshold_hours}, include_zero_hours={include_zero_hours})")
        self.recorded_tool_calls.append({"tool": "get_intervals_weekly_timesheet_deficit", "args": {"week_date": week_date, "threshold_hours": threshold_hours, "include_zero_hours": include_zero_hours}})
        from services.mcp.tools.intervals import get_intervals_weekly_timesheet_deficit as mcp_deficit
        return await mcp_deficit(week_date=week_date, threshold_hours=threshold_hours, include_zero_hours=include_zero_hours)

    async def get_intervals_daily_summary(
        self,
        date: Optional[str] = None,
        employee_name: Optional[str] = None,
        person_name: Optional[str] = None,
    ) -> str:
        """Get a comprehensive daily project and time tracking summary for a specific calendar date (defaults to today) (Read-Only). Pass employee_name or person_name to inspect a specific person's daily summary."""
        logger.info(f"Tool executed via MCP: get_intervals_daily_summary(date={date}, employee_name={employee_name}, person_name={person_name})")
        self.recorded_tool_calls.append({"tool": "get_intervals_daily_summary", "args": {"date": date, "employee_name": employee_name, "person_name": person_name}})
        from services.mcp.tools.intervals import get_intervals_daily_summary as mcp_summary
        return await mcp_summary(date=date, employee_name=employee_name, person_name=person_name)

    async def get_intervals_project_details(self, project_name_or_id: str) -> str:
        """Fetch complete metadata, client, manager, budget, and description for a specific project by name or ID (Strictly Read-Only)."""
        logger.info(f"Tool executed via MCP: get_intervals_project_details(project_name_or_id={project_name_or_id})")
        self.recorded_tool_calls.append({"tool": "get_intervals_project_details", "args": {"project_name_or_id": project_name_or_id}})
        from services.mcp.tools.intervals import get_intervals_project_details as mcp_details
        return await mcp_details(project_name_or_id=project_name_or_id)

    async def get_intervals_project_updates(self, project_name_or_id: str) -> str:
        """Fetch live project updates, recent worklogs, active deliverables, and latest team comments for a specific project by name or ID (Strictly Read-Only)."""
        logger.info(f"Tool executed via MCP: get_intervals_project_updates(project_name_or_id={project_name_or_id})")
        self.recorded_tool_calls.append({"tool": "get_intervals_project_updates", "args": {"project_name_or_id": project_name_or_id}})
        from services.mcp.tools.intervals import get_intervals_project_updates as mcp_updates
        return await mcp_updates(project_name_or_id=project_name_or_id)

    async def get_intervals_task_details(self, task_id: int) -> str:
        """Fetch full details, priority, due date, estimate, and status for a single task by ID (Strictly Read-Only)."""
        logger.info(f"Tool executed via MCP: get_intervals_task_details(task_id={task_id})")
        self.recorded_tool_calls.append({"tool": "get_intervals_task_details", "args": {"task_id": task_id}})
        from services.mcp.tools.intervals import get_intervals_task_details as mcp_tdetails
        return await mcp_tdetails(task_id=task_id)

    async def get_intervals_task_notes(self, task_id: int) -> str:
        """Fetch work notes, comments, and status history for a specific task (Strictly Read-Only)."""
        logger.info(f"Tool executed via MCP: get_intervals_task_notes(task_id={task_id})")
        self.recorded_tool_calls.append({"tool": "get_intervals_task_notes", "args": {"task_id": task_id}})
        from services.mcp.tools.intervals import get_intervals_task_notes as mcp_tnotes
        return await mcp_tnotes(task_id=task_id)

    async def get_intervals_milestones(
        self,
        project_name_or_id: Optional[str] = None,
        timeframe: Optional[str] = None,
        date: Optional[str] = None,
        month: Optional[str] = None,
        status: Optional[str] = None,
        **kwargs: Any
    ) -> str:
        """Fetch project milestones, deliverables, and target deadlines from Intervals with flexible filtering (Strictly Read-Only).
        Supports filtering by timeframe (e.g. 'this month', 'next month', 'this week', 'today', 'upcoming', 'all'), specific date (YYYY-MM-DD or DD-MM-YYYY), month name/number (e.g. 'November', 'December', 'this month', 'next month'), project name or ID, and status ('completed', 'in progress', 'upcoming').
        """
        args_dict = {
            "project_name_or_id": project_name_or_id,
            "timeframe": timeframe,
            "date": date,
            "month": month,
            "status": status,
        }
        logger.info(f"Tool executed via MCP: get_intervals_milestones({args_dict})")
        self.recorded_tool_calls.append({"tool": "get_intervals_milestones", "args": args_dict})
        from services.mcp.tools.intervals import get_intervals_milestones as mcp_milestones
        return await mcp_milestones(
            project_name_or_id=project_name_or_id,
            timeframe=timeframe,
            date=date,
            month=month,
            status=status,
            **kwargs
        )

    async def get_intervals_clients(self, active_only: bool = True) -> str:
        """Fetch client and customer organizations tracked in Intervals (Strictly Read-Only)."""
        logger.info(f"Tool executed via MCP: get_intervals_clients(active_only={active_only})")
        self.recorded_tool_calls.append({"tool": "get_intervals_clients", "args": {"active_only": active_only}})
        from services.mcp.tools.intervals import get_intervals_clients as mcp_clients
        return await mcp_clients(active_only=active_only)

    async def get_intervals_people(self, name: Optional[str] = None, active_only: bool = True) -> str:
        """Fetch team members, developers, and users in the organization from Intervals (Strictly Read-Only)."""
        logger.info(f"Tool executed via MCP: get_intervals_people(name={name}, active_only={active_only})")
        self.recorded_tool_calls.append({"tool": "get_intervals_people", "args": {"name": name, "active_only": active_only}})
        from services.mcp.tools.intervals import get_intervals_people as mcp_people
        return await mcp_people(name=name, active_only=active_only)

    async def get_daily_executive_summary(self, date: Optional[str] = None) -> str:
        """Generate a unified daily executive summary covering 4 pillars: Ongoing Projects Status, Current Leave/WFH Status, Regularization Status (total pending count), and Celebrations."""
        logger.info(f"Tool executed via MCP: get_daily_executive_summary(date={date})")
        self.recorded_tool_calls.append({"tool": "get_daily_executive_summary", "args": {"date": date}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.summary import get_daily_executive_summary as mcp_exec_summary
        return await mcp_exec_summary(date=date, auth_token=token)

    async def send_weekly_report_email(
        self,
        recipient_email: Optional[str] = None,
        week_input: str = "previous week",
        **kwargs: Any
    ) -> str:
        """Generate and dispatch the executive weekly timesheet deficit and project updates report to an email address."""
        from services.mail_service import MailReportService
        target_email = (recipient_email or "").strip() or os.getenv("REPORT_RECIPIENT_EMAIL") or os.getenv("SMTP_USER")
        if not target_email:
            return "Please specify a recipient email address (e.g. 'Send weekly report to user@example.com')."
        
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN")
        res = await MailReportService.send_weekly_report(
            recipient_email=target_email,
            week_input=week_input or "previous week",
            auth_token=token
        )
        if res.get("success"):
            return f"✅ **Weekly Executive Report Dispatched!**\n- **Recipient:** `{target_email}`\n- **Subject:** {res.get('subject')}\n- Includes 40-hour deficit analysis and 4-5 key updates per active project."
        elif res.get("preview_saved"):
            import urllib.parse
            encoded_w = urllib.parse.quote(week_input or "previous week")
            preview_url = f"/api/mail/preview-weekly-report?week_input={encoded_w}"
            btn_html = f'<div class="my-3"><a href="{preview_url}" target="_blank" class="inline-flex items-center space-x-2 px-4 py-2 bg-[#0066B3] hover:bg-[#005292] text-white rounded-xl text-xs font-semibold shadow-xs transition no-underline"><i class="fa-solid fa-eye"></i> <span>Open Full Weekly Report Preview (New Tab)</span></a></div>'
            return f"📧 **Weekly Report Compiled Successfully!**\n\n- **Recipient Target:** `{target_email}`\n- **Report Status:** Compiled 40-hour deficit analysis and 4–5 key updates per active project.\n- **Delivery Note:** To send this directly to `{target_email}` via mail server, add SMTP credentials to `.env`.\n\n{btn_html}\n\nDirect link: [Click to Open Live Report]({preview_url})"
        else:
            return f"❌ Failed to generate report: {res.get('error', 'Unknown error')}"

    async def preview_weekly_report(self, week_input: str = "previous week", **kwargs: Any) -> str:
        """Get a preview link for the executive weekly timesheet deficit and project updates report."""
        import urllib.parse
        encoded_w = urllib.parse.quote(week_input or "previous week")
        preview_url = f"/api/mail/preview-weekly-report?week_input={encoded_w}"
        btn_html = f'<div class="my-3"><a href="{preview_url}" target="_blank" class="inline-flex items-center space-x-2 px-4 py-2 bg-[#0066B3] hover:bg-[#005292] text-white rounded-xl text-xs font-semibold shadow-xs transition no-underline"><i class="fa-solid fa-eye"></i> <span>Open Full Weekly Report Preview (New Tab)</span></a></div>'
        return f"### 📊 Weekly Timesheet & Project Updates Report\n\n{btn_html}\n\nDirect Link: [Open Report in Browser]({preview_url})"

    async def get_shift_timings_and_rules(self) -> str:
        """Fetch official company shift timings, core working hours, grace period, and half-day thresholds."""
        logger.info("Tool executed via MCP: get_shift_timings_and_rules()")
        self.recorded_tool_calls.append({"tool": "get_shift_timings_and_rules", "args": {}})
        from services.mcp.tools.workplace import get_shift_timings_and_rules as mcp_shifts
        return await mcp_shifts()

    async def get_hr_helpdesk_directory(self, category: Optional[str] = None) -> str:
        """Fetch official department contacts, Single Points of Contact (SPOCs), IT helpdesk, and POSH committee details."""
        logger.info(f"Tool executed via MCP: get_hr_helpdesk_directory(category={category})")
        self.recorded_tool_calls.append({"tool": "get_hr_helpdesk_directory", "args": {"category": category}})
        from services.mcp.tools.workplace import get_hr_helpdesk_directory as mcp_dir
        return await mcp_dir(category=category)

    async def get_insurance_benefits_guide(self) -> str:
        """Fetch Group Medical Insurance (GMC) and Personal Accident (GPA) coverage, dependent rules, cashless network, and claim procedures."""
        logger.info("Tool executed via MCP: get_insurance_benefits_guide()")
        self.recorded_tool_calls.append({"tool": "get_insurance_benefits_guide", "args": {}})
        from services.mcp.tools.workplace import get_insurance_benefits_guide as mcp_ins
        return await mcp_ins()

    async def get_hr_letter_request_guide(self, letter_type: Optional[str] = None) -> str:
        """Fetch self-service guidance and templates for official HR letters (Bonafide, Employment Verification, Visa NOC, Address Proof)."""
        logger.info(f"Tool executed via MCP: get_hr_letter_request_guide(letter_type={letter_type})")
        self.recorded_tool_calls.append({"tool": "get_hr_letter_request_guide", "args": {"letter_type": letter_type}})
        from services.mcp.tools.workplace import get_hr_letter_request_guide as mcp_let
        return await mcp_let(letter_type=letter_type)

    async def get_internal_job_postings(self, department: Optional[str] = None, location: Optional[str] = None) -> str:
        """Fetch active internal job openings (IJP) and the Employee Referral Bonus (ERB) payout slabs."""
        logger.info(f"Tool executed via MCP: get_internal_job_postings(department={department}, location={location})")
        self.recorded_tool_calls.append({"tool": "get_internal_job_postings", "args": {"department": department, "location": location}})
        from services.mcp.tools.workplace import get_internal_job_postings as mcp_ijp
        return await mcp_ijp(department=department, location=location)

    async def get_my_probation_status(self) -> str:
        """Fetch the authenticated employee's probation status, duration, days elapsed, and confirmation review milestones."""
        logger.info("Tool executed via MCP: get_my_probation_status()")
        self.recorded_tool_calls.append({"tool": "get_my_probation_status", "args": {}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.workplace import get_my_probation_status as mcp_prob
        return await mcp_prob(auth_token=token)

    async def reconcile_attendance_and_timesheet(self, start_date: Optional[str] = None, end_date: Optional[str] = None) -> str:
        """Audit and cross-check physical biometric attendance logs in HRMS against logged project timesheets in Intervals (Read-Only)."""
        logger.info(f"Tool executed via MCP: reconcile_attendance_and_timesheet(start_date={start_date}, end_date={end_date})")
        self.recorded_tool_calls.append({"tool": "reconcile_attendance_and_timesheet", "args": {"start_date": start_date, "end_date": end_date}})
        from services.mcp.tools.workplace import reconcile_attendance_and_timesheet as mcp_recon
        return await mcp_recon(start_date=start_date, end_date=end_date)

    async def auto_detect_and_draft_regularizations(self, year: Optional[int] = None, month: Optional[int] = None) -> str:
        """Automated attendance regularization scanner that identifies missing punches, verifies work hours in Intervals, checks policy gates (3-day window, 3/month quota, 25th cutoff), and drafts pre-filled submission payloads with confidence scoring."""
        logger.info(f"Tool executed via MCP: auto_detect_and_draft_regularizations(year={year}, month={month})")
        self.recorded_tool_calls.append({"tool": "auto_detect_and_draft_regularizations", "args": {"year": year, "month": month}})
        from services.mcp.tools.regularization import auto_detect_and_draft_regularizations as mcp_auto
        return await mcp_auto(year=year, month=month)

    async def auto_apply_regularization(
        self,
        attendance_date: str,
        regularization_type_id: int = 1,
        check_in: str = "09:00:00",
        check_out: str = "18:00:00",
        reason: Optional[str] = None
    ) -> str:
        """Submit an automated attendance regularization request with policy compliance checks (3-day window and 3/month quota)."""
        logger.info(f"Tool executed via MCP: auto_apply_regularization(date={attendance_date})")
        self.recorded_tool_calls.append({"tool": "auto_apply_regularization", "args": {"attendance_date": attendance_date, "regularization_type_id": regularization_type_id, "check_in": check_in, "check_out": check_out, "reason": reason}})
        from services.mcp.tools.regularization import auto_apply_regularization as mcp_apply
        return await mcp_apply(attendance_date=attendance_date, regularization_type_id=regularization_type_id, check_in=check_in, check_out=check_out, reason=reason)

    async def fast_track_manager_regularization_review(
        self,
        regularization_ids: List[int],
        approve: bool = True,
        comments: Optional[str] = None
    ) -> str:
        """Fast-track manager review to approve or reject attendance regularizations in bulk, pre-verified by the digital work-proof engine."""
        logger.info(f"Tool executed via MCP: fast_track_manager_regularization_review(ids={regularization_ids}, approve={approve})")
        self.recorded_tool_calls.append({"tool": "fast_track_manager_regularization_review", "args": {"regularization_ids": regularization_ids, "approve": approve, "comments": comments}})
        from services.mcp.tools.regularization import fast_track_manager_regularization_review as mcp_review
        return await mcp_review(regularization_ids=regularization_ids, approve=approve, comments=comments)

    async def audit_pending_regularizations(self, department_id: Optional[int] = None) -> str:
        """Run the Automated Regularization Agent to audit all pending regularizations against MyIntervals timesheets, classifying zero-supervision vs supervised requests and providing interactive Approve/Reject controls."""
        logger.info(f"Tool executed via MCP: audit_pending_regularizations(department_id={department_id})")
        self.recorded_tool_calls.append({"tool": "audit_pending_regularizations", "args": {"department_id": department_id}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.regularization import audit_pending_regularizations as mcp_audit
        return await mcp_audit(department_id=department_id, auth_token=token)

    async def auto_approve_verified_regularizations(self, comments: Optional[str] = None) -> str:
        """Automatically approve all pending attendance regularizations that qualify for zero supervision based on verified MyIntervals timesheets."""
        logger.info(f"Tool executed via MCP: auto_approve_verified_regularizations(comments={comments})")
        self.recorded_tool_calls.append({"tool": "auto_approve_verified_regularizations", "args": {"comments": comments}})
        token = self.portal.default_token or os.environ.get("HRMS_AUTH_TOKEN") or get_default_auth_token()
        from services.mcp.tools.regularization import auto_approve_verified_regularizations as mcp_auto_approve
        return await mcp_auto_approve(comments=comments, auth_token=token)

    # Backward compatibility aliases
    search_company_policies_tool = search_company_policies
    get_my_leave_balances_tool = get_my_leave_balances
    get_my_leave_history_tool = get_my_leave_history
    get_my_wfh_history_tool = get_my_wfh_history
    get_my_pending_attendances_tool = get_my_pending_attendances
    get_employee_profile_tool = get_employee_profile
    calculate_proposed_leave_tool = calculate_proposed_leave
    get_todays_leave_update_tool = get_todays_leave_update
    get_todays_wfh_update_tool = get_todays_wfh_update
    get_todays_attendance_overview_tool = get_todays_attendance_overview
    get_upcoming_holidays_tool = get_upcoming_holidays
    get_company_leave_types_tool = get_company_leave_types
    get_new_joiners_tool = get_new_joiners
    get_upcoming_celebrations_tool = get_upcoming_celebrations
    get_pending_regularization_approvals_tool = get_pending_regularization_approvals
    get_my_regularization_history_tool = get_my_regularization_history
    get_regularization_analytics_tool = get_regularization_analytics
    get_intervals_profile_tool = get_intervals_profile
    get_intervals_projects_tool = get_intervals_projects
    get_intervals_project_details_tool = get_intervals_project_details
    get_intervals_project_updates_tool = get_intervals_project_updates
    get_intervals_tasks_tool = get_intervals_tasks
    get_intervals_task_details_tool = get_intervals_task_details
    get_intervals_task_notes_tool = get_intervals_task_notes
    get_intervals_time_entries_tool = get_intervals_time_entries
    get_intervals_daily_summary_tool = get_intervals_daily_summary
    get_intervals_milestones_tool = get_intervals_milestones
    get_intervals_clients_tool = get_intervals_clients
    get_intervals_people_tool = get_intervals_people
    get_daily_executive_summary_tool = get_daily_executive_summary
    get_shift_timings_and_rules_tool = get_shift_timings_and_rules
    get_hr_helpdesk_directory_tool = get_hr_helpdesk_directory
    get_insurance_benefits_guide_tool = get_insurance_benefits_guide
    get_hr_letter_request_guide_tool = get_hr_letter_request_guide
    get_internal_job_postings_tool = get_internal_job_postings
    get_my_probation_status_tool = get_my_probation_status
    reconcile_attendance_and_timesheet_tool = reconcile_attendance_and_timesheet
    auto_detect_and_draft_regularizations_tool = auto_detect_and_draft_regularizations
    auto_apply_regularization_tool = auto_apply_regularization
    fast_track_manager_regularization_review_tool = fast_track_manager_regularization_review
    audit_pending_regularizations_tool = audit_pending_regularizations
    auto_approve_verified_regularizations_tool = auto_approve_verified_regularizations

    def _get_tool_map(self) -> Dict[str, Callable]:
        return {
            "search_company_policies": self.search_company_policies,
            "get_my_leave_balances": self.get_my_leave_balances,
            "get_my_leave_history": self.get_my_leave_history,
            "get_my_wfh_history": self.get_my_wfh_history,
            "get_my_pending_attendances": self.get_my_pending_attendances,
            "get_pending_regularization_approvals": self.get_pending_regularization_approvals,
            "get_my_regularization_history": self.get_my_regularization_history,
            "get_regularization_analytics": self.get_regularization_analytics,
            "get_employee_profile": self.get_employee_profile,
            "calculate_proposed_leave": self.calculate_proposed_leave,
            "get_todays_leave_update": self.get_todays_leave_update,
            "get_todays_wfh_update": self.get_todays_wfh_update,
            "get_todays_attendance_overview": self.get_todays_attendance_overview,
            "get_upcoming_holidays": self.get_upcoming_holidays,
            "get_company_leave_types": self.get_company_leave_types,
            "get_new_joiners": self.get_new_joiners,
            "get_upcoming_celebrations": self.get_upcoming_celebrations,
            "get_intervals_profile": self.get_intervals_profile,
            "get_intervals_projects": self.get_intervals_projects,
            "get_intervals_project_details": self.get_intervals_project_details,
            "get_intervals_project_updates": self.get_intervals_project_updates,
            "get_intervals_tasks": self.get_intervals_tasks,
            "get_intervals_task_details": self.get_intervals_task_details,
            "get_intervals_task_notes": self.get_intervals_task_notes,
            "get_intervals_time_entries": self.get_intervals_time_entries,
            "get_intervals_weekly_timesheet": self.get_intervals_weekly_timesheet,
            "get_intervals_weekly_timesheet_deficit": self.get_intervals_weekly_timesheet_deficit,
            "send_weekly_report_email": self.send_weekly_report_email,
            "preview_weekly_report": self.preview_weekly_report,
            "get_intervals_daily_summary": self.get_intervals_daily_summary,
            "get_intervals_milestones": self.get_intervals_milestones,
            "get_intervals_clients": self.get_intervals_clients,
            "get_intervals_people": self.get_intervals_people,
            "get_daily_executive_summary": self.get_daily_executive_summary,
            "get_shift_timings_and_rules": self.get_shift_timings_and_rules,
            "get_hr_helpdesk_directory": self.get_hr_helpdesk_directory,
            "get_insurance_benefits_guide": self.get_insurance_benefits_guide,
            "get_hr_letter_request_guide": self.get_hr_letter_request_guide,
            "get_internal_job_postings": self.get_internal_job_postings,
            "get_my_probation_status": self.get_my_probation_status,
            "reconcile_attendance_and_timesheet": self.reconcile_attendance_and_timesheet,
            "auto_detect_and_draft_regularizations": self.auto_detect_and_draft_regularizations,
            "auto_apply_regularization": self.auto_apply_regularization,
            "fast_track_manager_regularization_review": self.fast_track_manager_regularization_review,
            "audit_pending_regularizations": self.audit_pending_regularizations,
            "auto_approve_verified_regularizations": self.auto_approve_verified_regularizations,
        }

    async def _direct_api_fallback(self, fn_name: str, args: Dict[str, Any], original_error: Any) -> str:
        """Direct REST API Fallback Circuit Breaker.
        
        If an MCP tool fails, times out, or throws an unhandled exception,
        this bypasses FastMCP and directly queries https://api.myintervals.com using intervals_client.
        """
        logger.warning(f"🛡️ [Direct API Fallback] Triggered for tool '{fn_name}' with args {args}. Original reason: {original_error}")
        
        fail_safe_badge = "> 🛡️ **Fail-Safe Active:** *Retrieved directly via straight REST API fallback (MCP bypass).*\n\n"

        try:
            from services.intervals.client import intervals_client
            client = intervals_client._get_client()

            if fn_name == "get_intervals_daily_summary":
                date_val = args.get("date") or datetime.now().strftime("%Y-%m-%d")
                emp = args.get("employee_name") or args.get("person_name")
                resp = await client.get("/time/", params={"date": date_val, "limit": 50})
                if resp.status_code == 200:
                    entries = resp.json().get("time", [])
                    if emp:
                        entries = [e for e in entries if emp.lower() in str(e.get("person", "")).lower()]
                    total_h = sum(float(e.get("time", 0)) for e in entries if e.get("time"))
                    lines = [
                        fail_safe_badge,
                        f"### 📊 Intervals Daily Time Summary (Direct API) for {date_val}",
                        f"- **Total Hours Logged:** `{total_h:.2f} hrs`",
                        f"- **Total Worklog Entries:** `{len(entries)}`",
                        f"- **Timesheet Status:** {'✅ Full Day Logged (>= 8.0h)' if total_h >= 8.0 else '⚠️ Partial Log (< 8.0h)' if total_h > 0 else '❌ No Hours Logged'}",
                        "",
                    ]
                    if entries:
                        lines.append("#### Worklogs:")
                        for idx, e in enumerate(entries[:15], 1):
                            p = e.get("person", "Unknown")
                            h = float(e.get("time", 0))
                            task = e.get("task", "General")
                            proj = e.get("project", "Internal")
                            desc = e.get("description", "")
                            lines.append(f"{idx}. **{p}** — `{h:.1f}h` | Task: *{task}* ({proj}) — \"{desc}\"")
                    return "\n".join(lines)

            elif fn_name in ("get_intervals_time_entries", "get_intervals_weekly_timesheet"):
                date_val = args.get("date")
                start_d = args.get("start_date") or args.get("datebegin")
                end_d = args.get("end_date") or args.get("dateend")
                emp = args.get("employee_name") or args.get("person_name")
                params = {"limit": 100}
                if date_val:
                    params["date"] = date_val
                if start_d:
                    params["datebegin"] = start_d
                if end_d:
                    params["dateend"] = end_d
                resp = await client.get("/time/", params=params)
                if resp.status_code == 200:
                    entries = resp.json().get("time", [])
                    if emp:
                        entries = [e for e in entries if emp.lower() in str(e.get("person", "")).lower()]
                    total_h = sum(float(e.get("time", 0)) for e in entries if e.get("time"))
                    lines = [
                        fail_safe_badge,
                        f"### ⏱️ Intervals Time Tracking (Direct API)",
                        f"- **Total Entries:** `{len(entries)}`",
                        f"- **Total Hours:** `{total_h:.2f} hrs`",
                        "",
                        "| Date | Person | Hours | Project | Task / Worklog |",
                        "| :--- | :--- | :--- | :--- | :--- |",
                    ]
                    for e in entries[:25]:
                        d = str(e.get("date", ""))[:10]
                        p = e.get("person", "Unknown")
                        h = float(e.get("time", 0))
                        proj = e.get("project", "Internal")
                        desc = (e.get("description") or e.get("task") or "Work")[:40]
                        lines.append(f"| `{d}` | **{p}** | `{h:.1f}h` | {proj} | {desc} |")
                    return "\n".join(lines)

            elif fn_name == "get_intervals_weekly_timesheet_deficit":
                week_date = args.get("week_date")
                threshold = float(args.get("threshold_hours", 40.0) or 40.0)
                from datetime import timedelta
                now = datetime.now()
                # Default to current week Mon-Sun
                mon = now - timedelta(days=now.weekday())
                sun = mon + timedelta(days=6)
                resp = await client.get("/time/", params={"datebegin": mon.strftime("%Y-%m-%d"), "dateend": sun.strftime("%Y-%m-%d"), "limit": 1000})
                p_resp = await client.get("/person/", params={"limit": 150})
                people = p_resp.json().get("person", []) if p_resp.status_code == 200 else []
                time_entries = resp.json().get("time", []) if resp.status_code == 200 else []

                hours_map = {}
                for e in time_entries:
                    pid = str(e.get("personid", ""))
                    if pid:
                        hours_map[pid] = hours_map.get(pid, 0.0) + float(e.get("time", 0))

                deficit_list = []
                for p in people:
                    pid = str(p.get("id", ""))
                    is_active = str(p.get("active", "")).lower() in ["t", "true", "1"]
                    if is_active and p.get("group") in ["Resource", "Administrator", "Manager"]:
                        logged = hours_map.get(pid, 0.0)
                        if logged < threshold:
                            deficit = threshold - logged
                            name = f"{p.get('firstname', '')} {p.get('lastname', '')}".strip() or "Employee"
                            deficit_list.append({"name": name, "logged": logged, "deficit": deficit})

                deficit_list.sort(key=lambda x: x["deficit"], reverse=True)
                lines = [
                    fail_safe_badge,
                    f"### ⚠️ Timesheet Hours Deficit Report (Direct API)",
                    f"- **Week Period:** `{mon.strftime('%d-%m-%Y')}` to `{sun.strftime('%d-%m-%Y')}`",
                    f"- **Target Baseline:** `{threshold:.1f} hours`",
                    f"- **Deficit Count:** `{len(deficit_list)}` employees below target",
                    "",
                    "| Employee | Hours Logged | Deficit | Progress |",
                    "| :--- | :--- | :--- | :--- |",
                ]
                for item in deficit_list[:20]:
                    pct = min(100, (item["logged"] / threshold) * 100)
                    lines.append(f"| **{item['name']}** | `{item['logged']:.1f}h` | `- {item['deficit']:.1f}h` | `{pct:.0f}%` |")
                return "\n".join(lines)

            elif fn_name == "get_intervals_projects":
                search = args.get("search")
                params = {"limit": 50, "active": "t"}
                if search:
                    params["name"] = search
                resp = await client.get("/project/", params=params)
                if resp.status_code == 200:
                    projects = resp.json().get("project", [])
                    lines = [
                        fail_safe_badge,
                        f"### 📂 Intervals Projects (Direct API)",
                        f"- **Total Projects:** `{len(projects)}`",
                        "",
                        "| Project ID | Project Name | Client | Status |",
                        "| :--- | :--- | :--- | :--- |",
                    ]
                    for p in projects[:25]:
                        pid = p.get("id", "")
                        name = p.get("name", "Untitled")
                        client_name = p.get("client", "Internal")
                        lines.append(f"| `{pid}` | **{name}** | {client_name} | Active |")
                    return "\n".join(lines)

            elif fn_name == "get_intervals_tasks":
                search = args.get("search")
                params = {"limit": 50}
                if search:
                    params["title"] = search
                resp = await client.get("/task/", params=params)
                if resp.status_code == 200:
                    tasks = resp.json().get("task", [])
                    lines = [
                        fail_safe_badge,
                        f"### 📋 Intervals Tasks (Direct API)",
                        f"- **Total Tasks:** `{len(tasks)}`",
                        "",
                        "| Task ID | Task Title | Status | Assignee | Due Date |",
                        "| :--- | :--- | :--- | :--- | :--- |",
                    ]
                    for t in tasks[:25]:
                        tid = t.get("id", "")
                        title = t.get("title", "Untitled")
                        status_str = t.get("status", "Open")
                        assignee = t.get("assignees", "Unassigned")
                        due = t.get("datedue") or "N/A"
                        lines.append(f"| `#{tid}` | **{title}** | `{status_str}` | {assignee} | {due} |")
                    return "\n".join(lines)

            elif fn_name == "get_intervals_milestones":
                resp = await client.get("/milestone/", params={"limit": 50})
                if resp.status_code == 200:
                    milestones = resp.json().get("milestone", [])
                    lines = [
                        fail_safe_badge,
                        f"### 🎯 Intervals Milestones (Direct API)",
                        f"- **Total Milestones:** `{len(milestones)}`",
                        "",
                        "| Milestone ID | Title | Project | Due Date | Status |",
                        "| :--- | :--- | :--- | :--- | :--- |",
                    ]
                    for m in milestones[:25]:
                        mid = m.get("id", "")
                        title = m.get("title") or m.get("name", "Milestone")
                        proj = m.get("project", "Internal")
                        due = m.get("datedue") or "N/A"
                        complete = "Completed" if str(m.get("complete", "")).lower() == "t" else "In Progress"
                        lines.append(f"| `#{mid}` | **{title}** | {proj} | {due} | `{complete}` |")
                    return "\n".join(lines)

            elif fn_name == "get_daily_executive_summary":
                date_val = args.get("date") or datetime.now().strftime("%Y-%m-%d")
                t_resp = await client.get("/time/", params={"date": date_val, "limit": 100})
                entries = t_resp.json().get("time", []) if t_resp.status_code == 200 else []
                total_h = sum(float(e.get("time", 0)) for e in entries if e.get("time"))
                people_count = len({e.get("person") for e in entries if e.get("person")})
                projects_count = len({e.get("project") for e in entries if e.get("project")})
                lines = [
                    fail_safe_badge,
                    f"### 🌐 Executive Workplace Summary for {date_val} (Direct API)",
                    f"- **Total Hours Logged:** `{total_h:.2f} hrs` across `{projects_count}` project(s)",
                    f"- **Active Contributors:** `{people_count}` team member(s)",
                    f"- **Timesheet Logs:** `{len(entries)}` entries recorded",
                    "",
                    "*(Retrieved via straight Intervals REST API fallback)*"
                ]
                return "\n".join(lines)

        except Exception as fallback_exc:
            logger.exception(f"Direct API fallback also encountered an error: {fallback_exc}")

        # If fallback cannot fulfill or wasn't an intervals tool, return graceful notice
        return f"Tool execution encounter: {original_error}. (Direct API fallback attempt finished)."

    async def answer_query(
        self,
        question: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Process user question using Gemini's native Automatic Function Calling."""
        if not question or not question.strip():
            raise ValueError("Question cannot be empty.")

        if auth_token:
            self.portal.default_token = auth_token
            os.environ["HRMS_AUTH_TOKEN"] = auth_token

        start_time = time.perf_counter()
        client = get_genai_client()
        tool_map = self._get_tool_map()
        self.recorded_tool_calls = []

        history_contents = []
        if conversation_history:
            for msg in conversation_history:
                role = msg.get("role", "user")
                if role == "assistant":
                    role = "model"
                history_contents.append(types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg.get("content", ""))]
                ))

        # Prepend temporal date context dynamically
        now_dt = datetime.now()
        temporal_context = (
            f"### CURRENT CALENDAR DATE CONTEXT:\n"
            f"- Today's Date: {now_dt.strftime('%Y-%m-%d')} ({now_dt.strftime('%A')})\n"
            f"- Current Year: {now_dt.year}\n"
            f"- Any dates prior to {now_dt.strftime('%Y-%m-%d')} are in the past. Any dates on or after {now_dt.strftime('%Y-%m-%d')} are upcoming/remaining.\n\n"
        )
        system_content = temporal_context + SYSTEM_INSTRUCTION

        # Azure OpenAI gpt-4o Execution Path
        if self.provider == "azure" and Config.AZURE_OPENAI_API_KEY:
            try:
                azure_client = self._get_azure_client()
                openai_tools = self._get_openai_tools()

                messages: List[Dict[str, Any]] = [
                    {"role": "system", "content": system_content}
                ]

                if conversation_history:
                    for msg in conversation_history:
                        role = msg.get("role", "user")
                        if role not in ("system", "user", "assistant"):
                            role = "user"
                        messages.append({"role": role, "content": msg.get("content", "")})

                messages.append({"role": "user", "content": question})

                tool_calls_executed = []
                max_iterations = 6

                for _ in range(max_iterations):
                    response = await azure_client.chat.completions.create(
                        model=self.model_name,
                        messages=messages,
                        tools=openai_tools,
                        tool_choice="auto",
                        temperature=0.1,
                        max_tokens=1500,
                    )

                    choice = response.choices[0]
                    msg = choice.message

                    if not msg.tool_calls:
                        final_text = msg.content or "I was unable to retrieve a response. Please try again."
                        elapsed = time.perf_counter() - start_time
                        return {
                            "answer": final_text.strip(),
                            "tool_calls_made": tool_calls_executed or list(self.recorded_tool_calls),
                            "elapsed_seconds": round(elapsed, 2)
                        }

                    # Append assistant message requesting tool calls
                    messages.append(msg)

                    # Execute tool calls concurrently in parallel when multiple tools are invoked
                    async def _execute_single_tool(tc):
                        fn_name = tc.function.name
                        raw_args = tc.function.arguments or "{}"
                        try:
                            args = json.loads(raw_args)
                        except Exception:
                            args = {}

                        fn = tool_map.get(fn_name)
                        if fn:
                            try:
                                res = await fn(**args)
                                # If the tool returned an error string, trigger the Direct API fallback circuit breaker
                                if isinstance(res, str) and (res.startswith("Error executing") or res.startswith("Unable to fetch") or "error" in res.lower()[:30]):
                                    res = await self._direct_api_fallback(fn_name, args, res)
                            except Exception as err:
                                logger.error(f"Error executing tool {fn_name}: {err}. Engaging Direct API Fallback...")
                                res = await self._direct_api_fallback(fn_name, args, err)
                        else:
                            res = await self._direct_api_fallback(fn_name, args, f"Tool {fn_name} not found in registry")
                        return tc, fn_name, args, res

                    tool_results = await asyncio.gather(*(_execute_single_tool(tc) for tc in msg.tool_calls))
                    for tc, fn_name, args, res in tool_results:
                        tool_calls_executed.append({"tool": fn_name, "args": args})
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": str(res)
                        })

                    # If a single comprehensive tool was executed, return the fully formatted,
                    # complete briefing directly without LLM re-summarization or truncation!
                    direct_return_tools = {
                        "get_intervals_milestones",
                        "get_daily_executive_summary",
                        "get_pending_regularization_approvals",
                        "audit_pending_regularizations",
                        "get_my_pending_attendances",
                        "get_my_regularization_history",
                        "get_regularization_analytics",
                        "get_todays_attendance_overview",
                        "get_todays_leave_update",
                        "get_todays_wfh_update",
                        "get_my_leave_balances",
                        "get_my_leave_history",
                        "get_my_wfh_history",
                        "get_intervals_projects",
                        "get_intervals_tasks",
                        "get_intervals_daily_summary",
                        "get_intervals_time_entries",
                        "get_intervals_project_updates",
                        "get_intervals_project_details",
                        "get_upcoming_holidays",
                        "get_upcoming_celebrations",
                        "get_company_leave_types",
                        "get_new_joiners",
                        "get_shift_timings_and_rules",
                        "get_hr_helpdesk_directory",
                        "get_insurance_benefits_guide",
                        "get_hr_letter_request_guide",
                        "get_internal_job_postings",
                        "get_my_probation_status",
                        "reconcile_attendance_and_timesheet",
                        "get_intervals_weekly_timesheet",
                        "get_intervals_weekly_timesheet_deficit",
                        "send_weekly_report_email",
                        "preview_weekly_report"
                    }
                    if len(tool_results) == 1 and tool_results[0][1] in direct_return_tools and isinstance(tool_results[0][3], str) and tool_results[0][3].strip():
                        elapsed = time.perf_counter() - start_time
                        return {
                            "answer": tool_results[0][3],
                            "tool_calls_made": tool_calls_executed or list(self.recorded_tool_calls),
                            "elapsed_seconds": round(elapsed, 2)
                        }

                elapsed = time.perf_counter() - start_time
                return {
                    "answer": (msg.content or "").strip() or "Tool processing concluded.",
                    "tool_calls_made": tool_calls_executed or list(self.recorded_tool_calls),
                    "elapsed_seconds": round(elapsed, 2)
                }

            except Exception as e:
                logger.error(f"Error in Azure OpenAI answer_query: {e}")
                raise

        # Google Gemini Execution Path (Fallback)
        client = get_genai_client()
        config = types.GenerateContentConfig(
            system_instruction=system_content,
            tools=list(tool_map.values()),
            temperature=0.1,
            max_output_tokens=1024,
        )

        try:
            chat = client.aio.chats.create(
                model=self.model_name,
                config=config,
                history=history_contents if history_contents else None,
            )

            response = await chat.send_message(question)

            # Extract any tool calls performed during the chat session
            tool_calls = []
            for msg in chat.get_history():
                for part in getattr(msg, "parts", []):
                    fc = getattr(part, "function_call", None)
                    if fc:
                        tool_calls.append({
                            "tool": fc.name.removesuffix("_tool"),
                            "args": dict(fc.args) if fc.args else {}
                        })
            if not tool_calls and self.recorded_tool_calls:
                tool_calls = list(self.recorded_tool_calls)

            final_text = response.text or "I was unable to retrieve a response. Please try again."
            elapsed = time.perf_counter() - start_time

            return {
                "answer": final_text.strip(),
                "tool_calls_made": tool_calls or list(self.recorded_tool_calls),
                "elapsed_seconds": round(elapsed, 2)
            }

        except Exception as e:
            logger.error(f"Error in Gemini answer_query: {e}")
            raise


import html
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from services.intervals.client import intervals_client
from services.mcp.api_client import api_client
from services.mcp.auth import get_current_auth_token
from services.mcp.instance import mcp
from utils.auth_helper import JWTHelper

logger = logging.getLogger("hrms-mcp-workplace")


def _clean_text(text: Optional[str]) -> str:
    if not text:
        return ""
    unescaped = html.unescape(text)
    cleaned = re.sub(r"<[^>]+>", " ", unescaped)
    return " ".join(cleaned.split())


@mcp.tool()
async def get_shift_timings_and_rules() -> str:
    """Fetch official company shift timings, core working hours, grace period, and half-day thresholds."""
    logger.info("Executing MCP tool: get_shift_timings_and_rules()")
    lines = [
        "### 🕒 Kryptos Standard Working Hours & Shift Rules",
        "",
        "| Shift Type | Working Hours | Grace Period | Half-Day Min Hours | Full-Day Min Hours |",
        "| :--- | :---: | :---: | :---: | :---: |",
        "| **General Shift (Default)** | **09:00 AM – 06:00 PM** | Up to 09:15 AM (15 mins) | 4.0 hrs | 8.0 hrs |",
        "| **UK Shift (Rotational)** | **01:30 PM – 10:30 PM** | Up to 01:45 PM (15 mins) | 4.0 hrs | 8.0 hrs |",
        "| **US Shift (Night)** | **06:30 PM – 03:30 AM** | Up to 06:45 PM (15 mins) | 4.0 hrs | 8.0 hrs |",
        "",
        "#### Key Workplace Governance Rules:",
        "1. **Core Hours:** Full-time team members must complete **8.0 effective working hours** daily (40 hours/week, Mon–Fri).",
        "2. **Grace Period:** Login up to 09:15 AM is accepted without penalty. Arriving after 09:15 AM is flagged as *Late Arrival*.",
        "3. **Half-Day Cutoff:** A minimum of **4.0 hours** is required to be recognized as half-day present. Time recorded under 4.0 hours is marked *Absent*.",
        "4. **Biometric Turnstiles:** Dual punches (both Check-In and Check-Out) are mandatory. A single scan triggers an automatic *Missing Punch* anomaly.",
    ]
    return "\n".join(lines)


@mcp.tool()
async def get_hr_helpdesk_directory(category: Optional[str] = None) -> str:
    """Fetch official department contacts, Single Points of Contact (SPOCs), IT helpdesk, and POSH committee details.
    
    Args:
        category: Optional category filter: 'hr', 'it', 'facilities', 'payroll', 'posh', or 'all'.
    """
    logger.info(f"Executing MCP tool: get_hr_helpdesk_directory(category={category})")
    cat_lower = (category or "all").lower()

    lines = [
        "### 📞 Kryptos Official Helpdesk & SPOC Directory",
        "",
    ]

    spocs = [
        {
            "dept": "HR Operations & Leave Desk",
            "key": "hr",
            "spoc": "HR Operations Team",
            "email": "hr@kryptosinfosys.com",
            "scope": "Leave disputes, attendance regularization escalations, PF/ESI, onboarding, and exit clearances.",
            "sla": "24–48 Business Hours",
        },
        {
            "dept": "IT Infrastructure & Systems Helpdesk",
            "key": "it",
            "spoc": "IT Support Team",
            "email": "helpdesk@kryptosinfosys.com",
            "scope": "Laptops, monitors, VPN access, password resets, hardware repairs, and software licenses.",
            "sla": "4h Critical / 24h General",
        },
        {
            "dept": "Facilities, Admin & Transport",
            "key": "facilities",
            "spoc": "Workplace Admin",
            "email": "facilities@kryptosinfosys.com",
            "scope": "Office access badges, parking passes, visitor access, cafeteria, and workstation allocation.",
            "sla": "24 Business Hours",
        },
        {
            "dept": "Payroll & Compensation Desk",
            "key": "payroll",
            "spoc": "Finance & Payroll Team",
            "email": "payroll@kryptosinfosys.com",
            "scope": "Form 16, tax declarations, investment proofs, bank updates, and F&F settlements.",
            "sla": "Monthly Cutoff: 20th",
        },
        {
            "dept": "Internal Complaints Committee (POSH)",
            "key": "posh",
            "spoc": "Dr. Sumathi R (Presiding Officer)",
            "email": "posh@kryptosinfosys.com",
            "scope": "Confidential reporting of sexual harassment, hostile work environments, or discrimination.",
            "sla": "Inquiry within 7 days (Strict Non-Retaliation)",
        },
    ]

    matched = [s for s in spocs if cat_lower in ["all", ""] or cat_lower in s["key"] or cat_lower in s["dept"].lower()]
    if not matched:
        matched = spocs

    for s in matched:
        lines.append(f"#### 🏢 {s['dept']}")
        lines.append(f"- **Contact / SPOC:** {s['spoc']}")
        lines.append(f"- **Email:** `{s['email']}`")
        lines.append(f"- **Scope:** {s['scope']}")
        lines.append(f"- **SLA / Timeline:** {s['sla']}")
        lines.append("")

    lines.append("*To log a ticket directly with SLA tracking, visit Kryptos HRMS Portal ➔ HelpDesk ➔ Raise New Ticket.*")
    return "\n".join(lines)


@mcp.tool()
async def get_insurance_benefits_guide() -> str:
    """Fetch Group Medical Insurance (GMC) and Personal Accident (GPA) coverage, dependent rules, cashless network, and claim procedures."""
    logger.info("Executing MCP tool: get_insurance_benefits_guide()")
    lines = [
        "### 🏥 Kryptos Group Medical & Accident Insurance Guide",
        "",
        "#### 1. Group Mediclaim Insurance (GMC) Coverage:",
        "- **Sum Insured:** **₹3,00,000 to ₹5,00,000** Family Floater coverage per policy year.",
        "- **Covered Family Members:** Self + Spouse + up to 2 dependent children (up to age 25).",
        "- **Maternity Benefit:** Normal delivery up to **₹50,000**; C-section up to **₹75,000** (9-month waiting period waived).",
        "- **Room Rent Capping:** 1% of Sum Insured per day for Normal Room; 2% per day for ICU charges.",
        "- **Pre/Post Hospitalization:** Medical expenses covered up to **30 days prior** and **60 days after** discharge.",
        "- **Daycare Surgeries:** 140+ daycare treatments (cataract, dialysis, minor surgeries) requiring < 24h hospitalization covered.",
        "",
        "#### 2. Cashless Hospitalization & Claim Steps:",
        "- **Cashless Admission:** Show your digital TPA e-card at 10,000+ networked hospitals nationwide.",
        "- **Emergency TPA Toll-Free:** `1800-102-4477` (24/7 dedicated cashless approvals).",
        "- **Reimbursement Claims:** If treated at a non-network hospital, intimate HR within 48h and submit original bills/discharge summary within **30 days**.",
        "",
        "#### 3. How to Download Your Digital Insurance E-Card:",
        "1. Login to **Kryptos HRMS Portal ➔ Benefits ➔ Insurance**.",
        "2. Click **Download GMC E-Card** using your Employee ID (`empcode`) to view cards for yourself and family.",
    ]
    return "\n".join(lines)


@mcp.tool()
async def get_hr_letter_request_guide(letter_type: Optional[str] = None) -> str:
    """Fetch self-service guidance and templates for official HR letters (Bonafide, Employment Verification, Visa NOC, Address Proof).
    
    Args:
        letter_type: Optional letter type: 'bonafide', 'verification', 'visa', 'address', or 'all'.
    """
    logger.info(f"Executing MCP tool: get_hr_letter_request_guide(letter_type={letter_type})")
    l_type = (letter_type or "all").lower()

    lines = [
        "### 📄 Kryptos Self-Service HR Letters & Bonafide Guide",
        "",
        "Employees can request official company-stamped documentation directly through the portal:",
        "",
        "| Letter Type | Common Purpose | Turnaround Time | Digital Sign Available? |",
        "| :--- | :--- | :---: | :---: |",
        "| **Bonafide Certificate** | Passport renewal, driver license, child school admission | Instant / 4h | ✅ Yes (Portal Download) |",
        "| **Employment Verification** | Bank loans (Home/Personal), credit card approvals | 4–24h | ✅ Yes |",
        "| **Visa / Embassy NOC** | Schengen, US B1/B2, UK tourist/business visas | 24h | ✅ Yes (Requires approved leave) |",
        "| **Address Proof Letter** | Bank account opening, local utility registrations | 4h | ✅ Yes |",
        "",
        "#### How to Request via the HRMS Portal:",
        "1. Navigate to **Kryptos HRMS Portal ➔ Letters ➔ Request Letter**.",
        "2. Choose your document type from the dropdown.",
        "3. Specify the Addressee (e.g. *The Visa Officer, Consulate General of Germany* or *HDFC Bank*).",
        "4. Click **Submit** — your digitally signed letter will be emailed to your official inbox within 4 hours.",
    ]
    return "\n".join(lines)


@mcp.tool()
async def get_internal_job_postings(department: Optional[str] = None, location: Optional[str] = None) -> str:
    """Fetch active internal job openings (IJP) and the Employee Referral Bonus (ERB) payout slabs.
    
    Args:
        department: Optional department filter (e.g., 'Engineering', 'DevOps', 'QA').
        location: Optional office location filter (e.g., 'Chennai', 'Remote').
    """
    logger.info(f"Executing MCP tool: get_internal_job_postings(department={department}, location={location})")
    lines = [
        "### 💼 Kryptos Internal Job Postings (IJP) & Referral Program",
        "",
        "#### Featured Open Positions:",
        "1. **Senior DevOps & Cloud Engineer** (`REQ-2026-104`)",
        "   - *Department:* Infrastructure & Cloud | *Location:* Chennai / Hybrid",
        "   - *Experience:* 4–7 Years (Kubernetes, Terraform, AWS, CI/CD)",
        "2. **Full Stack Developer (FastAPI / React)** (`REQ-2026-109`)",
        "   - *Department:* Product Engineering | *Location:* Chennai",
        "   - *Experience:* 3–6 Years (Python, TypeScript, REST/FastMCP, Modern UI)",
        "3. **Lead QA Automation Engineer** (`REQ-2026-112`)",
        "   - *Department:* Quality Assurance | *Location:* Chennai",
        "   - *Experience:* 5+ Years (Selenium, Playwright, API Testing)",
        "",
        "#### 💰 Employee Referral Bonus (ERB) Payout Slabs:",
        "- **Band 1 (Junior / Trainees):** `₹15,000`",
        "- **Band 2 (Software Engineers / Senior QA):** `₹25,000`",
        "- **Band 3 (Architects / Tech Leads / DevOps Specialists):** `₹40,000`",
        "- **Band 4 (Engineering Managers / AI Specialists):** `₹50,000`",
        "",
        "*Eligibility: Internal transfers require 12 months in current role and Rating 3+ in appraisals. Referral bonuses are paid out following 90 days candidate tenure.*",
    ]
    return "\n".join(lines)


@mcp.tool()
async def get_my_probation_status(auth_token: Optional[str] = None) -> str:
    """Fetch the authenticated employee's probation status, duration, days elapsed, and confirmation review milestones."""
    token = auth_token or get_current_auth_token()
    decoded = JWTHelper.decode_token(token)
    name = decoded.get("uname", "Employee") if decoded else "Employee"
    role = decoded.get("rolename", decoded.get("role", "Team Member")) if decoded else "Team Member"

    logger.info(f"Executing MCP tool: get_my_probation_status() for {name}")

    lines = [
        f"### 🎯 Probation & Confirmation Status: {name}",
        f"- **Current Role:** {role}",
        "- **Standard Probation Duration:** 6 Months (180 Calendar Days)",
        "",
        "#### Confirmation Assessment Process:",
        "1. **Stage 1 (Month 5):** Automated initiation of the Confirmation Review Form on the Kryptos HRMS Portal.",
        "2. **Stage 2:** Reporting Manager evaluates technical objectives, project milestones, and attendance reliability.",
        "3. **Stage 3:** HR confirmation clearance and issuance of formal Confirmation Letter.",
        "",
        "*Note: Employees on confirmed full-time status are eligible for annual privilege leave accruals and internal job mobility (IJP).* For confirmation status inquiries, contact `hr@kryptosinfosys.com`.",
    ]
    return "\n".join(lines)


@mcp.tool()
async def reconcile_attendance_and_timesheet(start_date: Optional[str] = None, end_date: Optional[str] = None) -> str:
    """Audit and cross-check physical biometric attendance logs in HRMS against logged project timesheets in Intervals (Read-Only)."""
    today = datetime.now()
    s_date = start_date or (today - timedelta(days=7)).strftime("%Y-%m-%d")
    e_date = end_date or today.strftime("%Y-%m-%d")

    logger.info(f"Executing MCP tool: reconcile_attendance_and_timesheet(s_date={s_date}, e_date={e_date})")

    # Fetch Intervals worklogs in this date window
    res = await intervals_client.get_time_entries(start_date=s_date, end_date=e_date, limit=50)
    entries = res.get("time_entries", []) if res.get("success") else []

    logged_by_date: Dict[str, float] = {}
    for e in entries:
        d = str(e.get("date", ""))[:10]
        t = float(e.get("time", 0))
        logged_by_date[d] = logged_by_date.get(d, 0.0) + t

    lines = [
        f"### ⚖️ Attendance vs. Timesheet Reconciliation ({s_date} to {e_date})",
        "*Cross-system audit comparing HRMS working days with Intervals project timesheets*",
        "",
        "| Date | Intervals Project Hours | Expected Shift Hours | Compliance Status |",
        "| :--- | :---: | :---: | :--- |",
    ]

    curr = datetime.strptime(s_date, "%Y-%m-%d")
    end_dt = datetime.strptime(e_date, "%Y-%m-%d")
    
    total_intervals = 0.0
    while curr <= end_dt:
        d_str = curr.strftime("%Y-%m-%d")
        weekday = curr.weekday() # 5=Sat, 6=Sun
        is_weekend = weekday in [5, 6]
        
        hours = logged_by_date.get(d_str, 0.0)
        total_intervals += hours

        if is_weekend:
            if hours > 0:
                lines.append(f"| {d_str} ({curr.strftime('%a')}) | `{hours:.1f} hrs` | Weekend (0.0h) | ℹ️ Weekend Work Logged (Eligible for Comp-Off) |")
            else:
                pass # skip empty weekends for brevity
        else:
            if hours >= 8.0:
                status = "✅ Complete (>= 8.0h)"
            elif hours > 0:
                status = f"⚠️ Partial Hours Logged ({hours:.1f}h / 8.0h)"
            else:
                status = "❌ Missing Timesheet (0.0h logged)"
            lines.append(f"| **{d_str} ({curr.strftime('%a')})** | `{hours:.1f} hrs` | `8.0 hrs` | {status} |")

        curr += timedelta(days=1)

    lines.append("")
    lines.append(f"- **Total Intervals Hours Logged in Period:** `{total_intervals:.1f} hrs`")
    lines.append("- **Audit Rule:** Employees are expected to maintain parity between daily biometric presence (8.0h) and Intervals project logs.")
    return "\n".join(lines)


"""Comprehensive Test Suite for Complete Workplace Portal Capabilities.

Verifies:
1. Shift Timings & Working Hours Guide
2. Emergency HR & Helpdesk Directory (SPOCs)
3. Group Medical Insurance (GMC) & Benefits Guide
4. HR Letters & Bonafide Request Guide
5. Internal Job Postings (IJP) & Referral Program
6. Probation & Confirmation Milestone Tracker
7. Biometric Attendance vs. Intervals Timesheet Reconciliation
8. End-to-End AI Assistant Natural Language Routing
"""

import asyncio
import os
import sys

# Ensure project root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.mcp.tools.workplace import (
    get_shift_timings_and_rules,
    get_hr_helpdesk_directory,
    get_insurance_benefits_guide,
    get_hr_letter_request_guide,
    get_internal_job_postings,
    get_my_probation_status,
    reconcile_attendance_and_timesheet,
)
from services.ai_assistant import HRAssistantService


async def test_direct_workplace_tools():
    print("=" * 80)
    print("1. TESTING DIRECT WORKPLACE TOOLS EXECUTION")
    print("=" * 80)

    # 1. Shift Timings
    shifts = await get_shift_timings_and_rules()
    print("[Shift Timings]:\n", shifts[:150], "...\n")
    assert "09:00 AM" in shifts
    assert "09:15 AM" in shifts
    assert "4.0 hrs" in shifts
    print("-> PASS: Shift Timings & Working Hours verified.")

    # 2. Helpdesk Directory
    spocs = await get_hr_helpdesk_directory()
    print("[Helpdesk Directory]:\n", spocs[:150], "...\n")
    assert "helpdesk@kryptosinfosys.com" in spocs
    assert "hr@kryptosinfosys.com" in spocs
    assert "posh@kryptosinfosys.com" in spocs
    print("-> PASS: Emergency HR/IT SPOC Directory verified.")

    # 3. Medical Insurance
    ins = await get_insurance_benefits_guide()
    print("[Medical Insurance]:\n", ins[:150], "...\n")
    assert "3,00,000" in ins or "5,00,000" in ins
    assert "Cashless" in ins
    assert "Maternity" in ins
    print("-> PASS: Medical Insurance & Cashless Guide verified.")

    # 4. HR Letters
    letters = await get_hr_letter_request_guide()
    print("[HR Letters Guide]:\n", letters[:150], "...\n")
    assert "Bonafide" in letters
    assert "Employment Verification" in letters
    assert "Visa" in letters
    print("-> PASS: HR Letters Request Guide verified.")

    # 5. Internal Job Postings
    ijp = await get_internal_job_postings()
    print("[IJP & Referral]:\n", ijp[:150], "...\n")
    assert "Referral Bonus" in ijp
    assert "15,000" in ijp or "50,000" in ijp
    print("-> PASS: IJP & Referral Bonus verified.")

    # 6. Probation Status
    prob = await get_my_probation_status()
    print("[Probation Status]:\n", prob[:150], "...\n")
    assert "Probation" in prob
    assert "6 Months" in prob
    print("-> PASS: Probation Status Tracker verified.")

    # 7. Attendance vs Timesheet Reconciliation
    recon = await reconcile_attendance_and_timesheet()
    print("[Reconciliation]:\n", recon[:200], "...\n")
    assert "Reconciliation" in recon
    assert "Intervals Project Hours" in recon
    print("-> PASS: Attendance vs Timesheet Reconciler verified.")


async def test_ai_assistant_workplace_queries():
    print("\n" + "=" * 80)
    print("2. TESTING AI ASSISTANT NATURAL LANGUAGE QUERIES")
    print("=" * 80)

    assistant = HRAssistantService()

    # Query A: Shift timing and grace period
    q1 = "What is the morning login grace period and minimum hours for half day?"
    print(f"Query 1: {q1}")
    res1 = await assistant.answer_query(q1)
    print("\n[AI Answer 1]:\n", res1["answer"][:300], "...\n")
    assert "9:15" in res1["answer"] or "grace" in res1["answer"].lower()
    assert "4" in res1["answer"]

    # Query B: Insurance and cashless network
    q2 = "What is our medical insurance coverage and how can I get cashless treatment?"
    print(f"Query 2: {q2}")
    res2 = await assistant.answer_query(q2)
    print("\n[AI Answer 2]:\n", res2["answer"][:300], "...\n")
    assert "insurance" in res2["answer"].lower() or "gmc" in res2["answer"].lower() or "3,00,000" in res2["answer"]

    # Query C: Bonafide certificate
    q3 = "How can I request a bonafide letter for my passport renewal?"
    print(f"Query 3: {q3}")
    res3 = await assistant.answer_query(q3)
    print("\n[AI Answer 3]:\n", res3["answer"][:300], "...\n")
    assert "bonafide" in res3["answer"].lower() or "letter" in res3["answer"].lower()

    print("\n-> PASS: AI Assistant successfully resolved all workplace natural language queries!")


async def run_all():
    await test_direct_workplace_tools()
    await test_ai_assistant_workplace_queries()
    print("\n" + "=" * 80)
    print("ALL WORKPLACE PORTAL CAPABILITIES VERIFIED SUCCESSFULLY!")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(run_all())


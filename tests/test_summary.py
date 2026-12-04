"""Tests for Unified Daily Executive Summarization.

Verifies the 4 core pillars:
1. Current status of ongoing projects (from Intervals)
2. Current leave and WFH status (from HRMS Portal)
3. Current regularization status (concise: just total numbers of pending regularizations)
4. Current birthday / special celebrations
"""

import asyncio
import os
import sys

# Ensure project root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.mcp.tools.summary import get_daily_executive_summary
from services.ai_assistant import HRAssistantService


async def test_direct_summary_tool():
    print("=" * 80)
    print("1. TESTING DIRECT UNIFIED SUMMARY TOOL EXECUTION")
    print("=" * 80)

    summary = await get_daily_executive_summary()
    print("[Direct Tool Output]:\n")
    print(summary)
    print("\n" + "-" * 80)

    # Verify Pillar 1: Ongoing Projects
    assert "Ongoing Projects Status" in summary
    assert "Internal Learning" in summary or "Active Ongoing Projects" in summary
    print("-> PASS: Pillar 1 (Ongoing Projects) verified.")

    # Verify Pillar 2: Leave & WFH Status
    assert "Leave & WFH Status" in summary
    assert "Employees on Leave Today" in summary
    assert "Employees Working From Home (WFH) Today" in summary
    print("-> PASS: Pillar 2 (Leave & WFH Status) verified.")

    # Verify Pillar 3: Regularization Status (Total pending numbers)
    assert "Current Regularization Status" in summary
    assert "Total Pending Regularization Requests" in summary
    print("-> PASS: Pillar 3 (Regularization Status with pending numbers) verified.")

    # Verify Pillar 4: Celebrations
    assert "Birthday & Special Celebrations" in summary
    print("-> PASS: Pillar 4 (Birthdays & Celebrations) verified.")


async def test_ai_assistant_summary_query():
    print("\n" + "=" * 80)
    print("2. TESTING AI ASSISTANT NATURAL LANGUAGE EXECUTIVE SUMMARY QUERY")
    print("=" * 80)

    assistant = HRAssistantService()
    query = "Give me a daily executive summary with project status, leave/wfh, pending regularization numbers, and celebrations"
    print(f"User Query: {query}\n")

    res = await assistant.answer_query(query)
    print("[AI Assistant Answer]:\n")
    print(res["answer"])
    print("\n[Tool Calls Made]:", res.get("tool_calls", []))

    ans = res["answer"]
    # Check that the 4 pillars are addressed in the answer
    assert "Project" in ans or "Internal Learning" in ans or "Intervals" in ans
    assert "Leave" in ans or "WFH" in ans or "Working From Home" in ans
    assert "Regularization" in ans or "Pending" in ans
    assert "Celebration" in ans or "Birthday" in ans or "Anniversary" in ans

    print("\n-> PASS: AI Assistant successfully generated unified 4-pillar executive summary!")


async def run_all():
    await test_direct_summary_tool()
    await test_ai_assistant_summary_query()
    print("\n" + "=" * 80)
    print("ALL UNIFIED EXECUTIVE SUMMARIZATION TESTS PASSED!")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(run_all())

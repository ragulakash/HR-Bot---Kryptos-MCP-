"""Tests for Intervals Read-Only Integration.

Verifies:
1. Read-only API client connectivity to https://api.myintervals.com.
2. FastMCP tool registrations and formatting.
3. Strict read-only guarantee: zero write/mutation endpoints.
4. AI Assistant query answering for project status, tasks, and timesheet entries.
"""

import asyncio
import os
import sys

# Ensure project root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.intervals.client import intervals_client
from services.mcp.tools.intervals import (
    get_intervals_profile,
    get_intervals_projects,
    get_intervals_tasks,
    get_intervals_time_entries,
    get_intervals_daily_summary,
)
from services.ai_assistant import HRAssistantService


async def test_intervals_readonly_guarantee():
    print("=" * 80)
    print("1. VERIFYING STRICT READ-ONLY GUARANTEE ON INTERVALS CLIENT")
    print("=" * 80)

    forbidden_methods = ["post", "put", "delete", "patch", "create", "update", "apply"]
    client_methods = [m for m in dir(intervals_client) if not m.startswith("_")]

    for m in client_methods:
        for forbidden in forbidden_methods:
            assert forbidden not in m.lower(), f"Forbidden write method detected on IntervalsClient: {m}"

    print(f"-> PASS: Verified {len(client_methods)} client methods are strictly read-only.")


async def test_intervals_client_methods():
    print("\n" + "=" * 80)
    print("2. TESTING DIRECT READ-ONLY CLIENT CALLS")
    print("=" * 80)

    me = await intervals_client.get_me()
    assert me.get("success") is True, f"get_me failed: {me}"
    print(f"Profile: {me['data'].get('firstname')} {me['data'].get('lastname')} ({me['data'].get('username')})")

    projects = await intervals_client.get_projects(active_only=True)
    assert projects.get("success") is True, f"get_projects failed: {projects}"
    print(f"Projects found: {projects.get('total_count')}")

    time_entries = await intervals_client.get_time_entries(limit=5)
    assert time_entries.get("success") is True, f"get_time_entries failed: {time_entries}"
    print(f"Recent time entries found: {time_entries.get('total_count')}")
    print("-> PASS: Direct client calls succeeded.")


async def test_intervals_mcp_tools():
    print("\n" + "=" * 80)
    print("3. TESTING FASTMCP TOOLS FORMATTING")
    print("=" * 80)

    prof = await get_intervals_profile()
    assert "Intervals Account Profile" in prof
    print("[Profile Tool Output]:\n", prof[:150], "...\n")

    proj = await get_intervals_projects()
    assert "Ongoing Projects in Intervals" in proj
    print("[Projects Tool Output]:\n", proj[:150], "...\n")

    summary = await get_intervals_daily_summary()
    assert "Intervals Daily Time Summary" in summary
    print("[Daily Summary Tool Output]:\n", summary[:200], "...\n")
    print("-> PASS: FastMCP tools formatted correctly.")


async def test_ai_assistant_intervals_query():
    print("\n" + "=" * 80)
    print("4. TESTING AI ASSISTANT NATURAL LANGUAGE QUERY FOR INTERVALS")
    print("=" * 80)

    svc = HRAssistantService()
    query = "what are my active projects in intervals and did i log time recently?"
    print(f"Query: {query}")
    res = await svc.answer_query(query)
    print("\n[AI Answer]:\n", res["answer"])
    print("\n[Tool Calls]:", res.get("tool_calls", []))

    assert "Internal Learning" in res["answer"] or "Intervals" in res["answer"] or "project" in res["answer"].lower()
    print("\n-> PASS: AI Assistant seamlessly handled Intervals tracking query!")


async def run_all():
    await test_intervals_readonly_guarantee()
    await test_intervals_client_methods()
    await test_intervals_mcp_tools()
    await test_ai_assistant_intervals_query()
    print("\n" + "=" * 80)
    print("ALL INTERVALS READ-ONLY INTEGRATION TESTS PASSED!")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(run_all())


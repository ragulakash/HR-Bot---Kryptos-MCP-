import asyncio
import os
import sys

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.ai_assistant import HRAssistantService

async def main():
    print("Testing Direct API Fallback Circuit Breaker...")
    assistant = HRAssistantService()
    
    # 1. Test get_intervals_daily_summary fallback
    print("\n--- Test 1: Daily Summary Fallback ---")
    res1 = await assistant._direct_api_fallback("get_intervals_daily_summary", {"date": "2026-11-20"}, "Simulated MCP Timeout")
    print(res1[:300] + "...\n")
    assert "Fail-Safe Active" in res1, "Fail-safe badge missing in res1"
    
    # 2. Test get_intervals_projects fallback
    print("--- Test 2: Projects Fallback ---")
    res2 = await assistant._direct_api_fallback("get_intervals_projects", {}, "Simulated FastMCP Exception")
    print(res2[:300] + "...\n")
    assert "Fail-Safe Active" in res2, "Fail-safe badge missing in res2"

    # 3. Test get_intervals_weekly_timesheet_deficit fallback
    print("--- Test 3: Weekly Deficit Fallback ---")
    res3 = await assistant._direct_api_fallback("get_intervals_weekly_timesheet_deficit", {"threshold_hours": 40}, "Simulated Server Crash")
    print(res3[:300] + "...\n")
    assert "Fail-Safe Active" in res3, "Fail-safe badge missing in res3"

    print("ALL FALLBACK TESTS PASSED!")

if __name__ == "__main__":
    asyncio.run(main())

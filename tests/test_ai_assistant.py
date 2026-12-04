import asyncio
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.ai_assistant import HRAssistantService
from utils.auth_helper import JWTHelper, get_default_auth_token


async def test_assistant_components():
    print("\n" + "=" * 60)
    print("TEST: AI Assistant & HRMS Portal Service")
    print("=" * 60)

    service = HRAssistantService()

    # 1. Test JWT Profile tool
    print("\n1. Testing Employee Profile Decoding...")
    profile = await service.get_employee_profile_tool()
    print("Profile output:\n", profile)
    assert "Employee" in profile or "session" in profile

    # 2. Test Policy RAG tool
    print("\n2. Testing Policy Document Search Tool...")
    try:
        policy_result = await service.search_company_policies_tool("annual leave approval")
        print("Policy output sample:\n", policy_result[:300] + "..." if len(policy_result) > 300 else policy_result)
    except Exception as e:
        print("Policy search note (Postgres connection):", e)

    # 3. Test Portal Tools
    print("\n3. Testing Portal Balance Tool...")
    balance_res = await service.get_my_leave_balances_tool(year=2026)
    print("Balance tool output:\n", balance_res)

    print("\n4. Testing Portal Attendance Tool...")
    att_res = await service.get_my_pending_attendances_tool()
    print("Attendance tool output:\n", att_res)

    print("\n5. Testing Portal WFH Tool...")
    wfh_res = await service.get_my_wfh_history_tool()
    print("WFH tool output:\n", wfh_res)

    print("\n" + "=" * 60)
    print("ALL AI ASSISTANT COMPONENT TESTS COMPLETED!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(test_assistant_components())

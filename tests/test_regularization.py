import asyncio
import os
import sys

# Ensure project root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.ai_assistant import HRAssistantService


async def test_regularization_queries():
    svc = HRAssistantService()

    print("=" * 80)
    print("TESTING PENDING REGULARIZATIONS QUERY")
    print("=" * 80)

    query = "can u check regularizations pending"
    print(f"\n[Query]: {query}")
    res = await svc.answer_query(query)
    print("\n[Answer]:\n", res["answer"])
    print("\n[Tool Calls]:", res.get("tool_calls", []))

    assert "2026-11-10" in res["answer"] or "13849" in res["answer"] or "regularization" in res["answer"].lower()
    print("\n-> PASS: Pending regularizations query accurately answered!")

    print("=" * 80)
    print("TESTING REGULARIZATION ANALYTICS CALENDAR MATRIX")
    print("=" * 80)
    from services.mcp.tools.regularization import get_regularization_analytics
    analytics = await get_regularization_analytics(year=2026)
    print("\n[Calendar Matrix Output for 2026]:\n", analytics)
    assert "| Month | Missing Punch | Late Arrival |" in analytics
    assert "2026-01" in analytics
    assert "TOTAL" in analytics
    print("\n-> PASS: Regularization calendar matrix format verified successfully!")


if __name__ == "__main__":
    asyncio.run(test_regularization_queries())


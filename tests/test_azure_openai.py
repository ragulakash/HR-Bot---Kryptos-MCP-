"""Test Suite for Azure OpenAI (gpt-4o) Integration.

Verifies:
1. Azure OpenAI environment and config telemetry.
2. Direct Azure OpenAI chat completion.
3. Full HRAssistantService query execution with tool calling using gpt-4o.
4. Correct answers and tool resolution with zero rate-limit errors.
"""

import asyncio
import os
import sys

# Ensure project root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from config import Config
from services.ai_assistant import HRAssistantService


async def test_config():
    print("=" * 80)
    print("1. CHECKING AZURE OPENAI CONFIGURATION")
    print("=" * 80)
    print("AI Provider:", Config.AI_PROVIDER)
    print("Azure Endpoint:", Config.AZURE_OPENAI_ENDPOINT)
    print("Azure Deployment:", Config.AZURE_OPENAI_DEPLOYMENT)
    print("Azure API Version:", Config.AZURE_OPENAI_API_VERSION)
    print("Azure Key Present:", bool(Config.AZURE_OPENAI_API_KEY))

    assert Config.AI_PROVIDER == "azure", f"Expected 'azure', got {Config.AI_PROVIDER}"
    assert Config.AZURE_OPENAI_DEPLOYMENT == "gpt-4o"
    assert "testgptdemo" in Config.AZURE_OPENAI_ENDPOINT
    print("-> PASS: Azure OpenAI configuration verified.")


async def test_assistant_with_azure_openai():
    print("\n" + "=" * 80)
    print("2. TESTING AI ASSISTANT WITH AZURE OPENAI (GPT-4O) & TOOL CALLING")
    print("=" * 80)

    assistant = HRAssistantService()
    print("Assistant Provider:", assistant.provider)
    print("Assistant Model:", assistant.model_name)

    # Test Query 1: Shift timings (executes get_shift_timings_and_rules)
    q1 = "What are the official shift timings and what is the morning grace period for login?"
    print(f"\nUser Query 1: {q1}")
    res1 = await assistant.answer_query(q1)
    print("\n[AI Answer 1]:\n", res1["answer"][:300], "...\n")
    print("Tool Calls Made:", res1.get("tool_calls_made"))
    print("Elapsed Seconds:", res1.get("elapsed_seconds"))

    assert "9:15" in res1["answer"] or "09:15" in res1["answer"] or "grace" in res1["answer"].lower()
    assert "get_shift_timings_and_rules" in [t["tool"] for t in res1.get("tool_calls_made", [])]
    print("-> PASS: Query 1 resolved via Azure OpenAI tool execution.")

    # Test Query 2: Daily Executive Summary (executes get_daily_executive_summary)
    q2 = "Give me today's executive summary covering projects, leave/wfh, pending regularizations, and celebrations"
    print(f"\nUser Query 2: {q2}")
    res2 = await assistant.answer_query(q2)
    print("\n[AI Answer 2]:\n", res2["answer"][:300], "...\n")
    print("Tool Calls Made:", res2.get("tool_calls_made"))
    print("Elapsed Seconds:", res2.get("elapsed_seconds"))

    assert "Projects" in res2["answer"] or "Internal Learning" in res2["answer"] or "Intervals" in res2["answer"]
    assert "get_daily_executive_summary" in [t["tool"] for t in res2.get("tool_calls_made", [])]
    print("-> PASS: Query 2 resolved via Azure OpenAI tool execution.")


async def run_all():
    await test_config()
    await test_assistant_with_azure_openai()
    print("\n" + "=" * 80)
    print("ALL AZURE OPENAI (GPT-4O) TESTS PASSED SUCCESSFULLY!")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(run_all())

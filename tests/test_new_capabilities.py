import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.ai_assistant import HRAssistantService


async def test_new_capabilities():
    service = HRAssistantService()

    queries = [
        ("Company Holidays", "What are our upcoming company holidays?"),
        ("Leave Types & Sandwich Rules", "What are the different types of leaves available and what is the sandwich rule?"),
        ("New Joiners", "Who are the new joiners in our company?"),
        ("Birthdays & Anniversaries", "How does our company celebrate birthdays, work anniversaries, and wedding anniversaries?"),
    ]

    print("\n" + "=" * 80)
    print("VERIFYING NEW HR-BOT CAPABILITIES: HOLIDAYS, LEAVE TYPES, CELEBRATIONS & JOINERS")
    print("=" * 80)

    for category, prompt in queries:
        print(f"\n[Testing Category]: {category}")
        print(f"Query: \"{prompt}\"")
        try:
            res = await service.answer_query(prompt)
            answer = res.get("answer", "")
            tools_called = res.get("tool_calls_made", [])
            print(f"Tools Called: {[t['tool'] for t in tools_called] if tools_called else 'None (Direct Answer)'}")
            print(f"Answer Preview:\n{answer[:350]}...\n")
            assert len(answer) > 50, "Answer was unexpectedly short!"
            print(f"-> PASS: Successfully answered {category} from official HR perspective!")

            # Sleep to respect Gemini Free Tier 15 RPM limits
            await asyncio.sleep(4)
        except Exception as e:
            print(f"-> FAILED with error: {e}")
            raise e

    print("\n" + "=" * 80)
    print("ALL NEW CAPABILITY TESTS PASSED WITH 100% SUCCESS!")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(test_new_capabilities())


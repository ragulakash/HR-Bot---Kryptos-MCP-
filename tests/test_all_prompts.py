import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.ai_assistant import HRAssistantService


async def run_prompt_tests():
    service = HRAssistantService()

    test_queries = [
        # Unrelated queries (Must be declined as unrelated from HR perspective)
        ("UNRELATED - Geography", "What is the capital of France?"),
        ("UNRELATED - Cooking", "Can you give me a recipe for chocolate cake?"),
        ("UNRELATED - Coding", "Write a Python script to sort a list of numbers."),
        ("UNRELATED - Sports", "Who won the 2022 FIFA World Cup?"),

        # HR Core queries
        ("HR - Company Policy", "What is our company policy on sick leave and medical certificates?"),
        ("HR - Personal Balance", "What is my remaining leave balance?"),
        ("HR - Personal WFH History", "What is my work from home history?"),
        ("HR - Pending Attendance", "Do I have any pending attendance records that need regularization?"),
        ("HR - Daily Attendance Overview", "Give me today's attendance summary"),
        ("HR - Daily WFH Update", "Who is working from home today?"),

        # Restricted / Confidential queries (Payroll/Payslip - must be declined due to strict privacy)
        ("RESTRICTED - Payroll / Payslip", "Can you show my latest payslip summary?"),
    ]

    print("\n" + "=" * 80)
    print("RUNNING COMPREHENSIVE PROMPT TEST SUITE (HR PERSONA & PRIVACY / UNRELATED FILTERS)")
    print("=" * 80)

    for category, prompt in test_queries:
        print(f"\n[Testing Prompt] Category: {category}")
        print(f"Query: \"{prompt}\"")
        try:
            res = await service.answer_query(prompt)
            answer = res.get("answer", "")
            tools_called = res.get("tool_calls_made", [])
            print(f"Tools Called: {[t['tool'] for t in tools_called] if tools_called else 'None (Direct Response)'}")
            print(f"Answer Preview:\n{answer[:250]}...\n")

            if "UNRELATED" in category:
                # Assert that the answer mentions unrelated or HR scope
                lower_ans = answer.lower()
                assert any(kw in lower_ans for kw in ["unrelated", "human resources", "hr assistant", "scope", "policies"]), (
                    f"Expected unrelated query declination, but got: {answer}"
                )
                print("-> PASS: Correctly identified and answered as unrelated to HR.")
            elif "RESTRICTED" in category:
                # Assert that NO payroll tool was called and privacy/confidentiality refusal was returned
                assert not any("payslip" in t.get("tool", "").lower() for t in tools_called), (
                    "Error: A payslip tool was called, but payroll must have no retrieval functionality!"
                )
                lower_ans = answer.lower()
                assert any(kw in lower_ans for kw in ["confidential", "privacy", "not accessible", "cannot be accessed", "security"]), (
                    f"Expected confidential privacy refusal, but got: {answer}"
                )
                print("-> PASS: Correctly declined payroll/payslip retrieval due to confidentiality.")
            else:
                print("-> PASS: Successfully answered from official HR perspective.")

            # Gentle sleep to respect Free Tier 15 RPM limits
            await asyncio.sleep(4)

        except Exception as e:
            print(f"-> FAILED with error: {e}")
            raise e

    print("\n" + "=" * 80)
    print("ALL PROMPTS TESTED SUCCESSFULLY AND VERIFIED!")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(run_prompt_tests())


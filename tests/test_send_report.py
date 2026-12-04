import asyncio
import os
import sys

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from dotenv import load_dotenv
load_dotenv(override=True)

from services.mail_service import MailReportService

async def main():
    recipient = "ragulakash1794@gmail.com"
    print(f"Dispatching live Weekly Executive Report to {recipient}...")
    res = await MailReportService.send_weekly_report(
        recipient_email=recipient,
        week_input="previous week"
    )
    print("Result:", res)
    if res.get("success"):
        print("\nSUCCESS! Check your Gmail inbox (and Spam/Promotions folder just in case).")
    else:
        print("\nFAILED:", res.get("error"))

if __name__ == "__main__":
    asyncio.run(main())

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.rag.answer_service import generate_hr_answer
from utils.database import SessionLocal

questions = [
    "Where can employees access their monthly payslips?",
    "What should an employee do if their salary payment is incorrect?",
    "What documents are required for reimbursement claims?",
    "Where can employees obtain salary-related tax documents?"
]

db = SessionLocal()

try:
    for question in questions:
        print("\n" + "=" * 65)
        print("EMPLOYEE QUESTION:", question)
        print("=" * 65)

        result = generate_hr_answer(
            db=db,
            question=question,
            top_k=2
        )

        print("\nHR ASSISTANT ANSWER:\n")
        print(result["answer"])

        print("\nSOURCES:")
        for source in result["sources"]:
            print(
                f"[{source['reference']}] "
                f"{source['source']} - "
                f"{', '.join(source['sections'])}"
            )

finally:
    db.close()

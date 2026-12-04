import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.rag.retrieval_service import search_similar_chunks
from utils.database import SessionLocal

questions = [
    "Does annual leave require manager approval?",
    "Where can employees check their leave balance?",
    "How can I cancel an annual leave request?"
]

db = SessionLocal()

try:
    for question in questions:
        print("\n" + "=" * 60)
        print("EMPLOYEE QUESTION:", question)
        print("=" * 60)

        results = search_similar_chunks(
            db=db,
            question=question,
            top_k=2
        )

        if not results:
            print("No relevant documents found.")
            continue

        for index, result in enumerate(results, start=1):
            print(f"\n--- RESULT {index} ---")
            print("Source:", result["source"])
            print("Sections:", result["sections"])
            print("Similarity:", result["similarity_score"])
            print("Content:\n", result["content"])

finally:
    db.close()

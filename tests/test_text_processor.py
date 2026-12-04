import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.rag.document_loader import load_document
from services.rag.text_processor import clean_text

file_path = "documents/policies/annual_leave_policy.txt"
documents = load_document(file_path)

for document in documents:
    cleaned_text = clean_text(document["text"])
    print("SOURCE:", document["source"])
    print("\nCLEANED CONTENT:\n")
    print(cleaned_text)

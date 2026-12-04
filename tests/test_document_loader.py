import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.rag.document_loader import load_document

file_path = "documents/policies/annual_leave_policy.txt"
documents = load_document(file_path)

print("Document loaded successfully!")
for document in documents:
    print("\nSource:", document["source"])
    print("File type:", document["file_type"])
    print("Page:", document["page"])
    print("\nExtracted content:")
    print(document["text"])

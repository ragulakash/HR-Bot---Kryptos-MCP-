import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.rag.chunker import chunk_document
from services.rag.document_loader import load_document
from services.rag.text_processor import clean_text

file_path = "documents/policies/annual_leave_policy.txt"
documents = load_document(file_path)

for document in documents:
    cleaned_text = clean_text(document["text"])
    chunks = chunk_document(
        text=cleaned_text,
        source=document["source"],
        page=document["page"],
        chunk_size=100,
        overlap=20
    )
    print("Total chunks:", len(chunks))
    for chunk in chunks:
        print(f"\n--- CHUNK {chunk['chunk_index']} ---")
        print("Source:", chunk["source"])
        print("Sections:", chunk["sections"])
        print("Word count:", chunk["word_count"])
        print("\nContent:\n", chunk["text"])

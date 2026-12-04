import math
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.rag.chunker import chunk_document
from services.rag.document_loader import load_document
from services.rag.embedding_service import (
    generate_document_embedding,
    generate_query_embedding,
)
from services.rag.text_processor import clean_text

# Load and process the policy
documents = load_document("documents/policies/annual_leave_policy.txt")
document = documents[0]
cleaned_text = clean_text(document["text"])
chunks = chunk_document(
    text=cleaned_text,
    source=document["source"],
    page=document["page"],
    chunk_size=100,
    overlap=20
)

# Generate an embedding for the first chunk
first_chunk = chunks[0]
document_vector = generate_document_embedding(first_chunk["text"])

print("Document embedding generated!")
print("Vector dimensions:", len(document_vector))
print("First 5 values:", document_vector[:5])

# Generate an embedding for an employee question
question = "Does annual leave require manager approval?"
query_vector = generate_query_embedding(question)

print("\nQuery embedding generated!")
print("Vector dimensions:", len(query_vector))

# Check vector normalization
magnitude = math.sqrt(sum(v ** 2 for v in document_vector))
print("Document vector magnitude (should be ~1.0):", round(magnitude, 4))

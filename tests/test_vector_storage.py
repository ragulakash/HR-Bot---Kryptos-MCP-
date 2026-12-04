import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from models.document_chunk import DocumentChunk
from services.rag.chunker import chunk_document
from services.rag.document_loader import load_document
from services.rag.text_processor import clean_text
from services.rag.vector_store import store_document_chunks
from utils.database import SessionLocal

# Load the HR policy
documents = load_document("documents/policies/annual_leave_policy.txt")
document = documents[0]
cleaned_text = clean_text(document["text"])

# Generate heading-aware chunks
chunks = chunk_document(
    text=cleaned_text,
    source=document["source"],
    page=document["page"],
    chunk_size=100,
    overlap=20
)

# Connect to PostgreSQL
db = SessionLocal()

try:
    # Generate embeddings and store chunks
    stored_chunks = store_document_chunks(db, chunks)
    print("Document chunks stored successfully!")
    print("Total chunks stored:", len(stored_chunks))

    # Verify stored records
    records = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.source == document["source"])
        .order_by(DocumentChunk.chunk_index)
        .all()
    )

    print("\n--- STORED DATABASE RECORDS ---")
    for record in records:
        print(f"\nChunk ID: {record.id}")
        print(f"Source: {record.source}")
        print(f"Sections: {record.sections}")
        print(f"Chunk Index: {record.chunk_index}")
        print(f"Embedding length: {len(record.embedding)}")

finally:
    db.close()

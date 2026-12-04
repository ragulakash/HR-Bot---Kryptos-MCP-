from sqlalchemy.orm import Session

from models.document_chunk import DocumentChunk
from services.rag.embedding_service import generate_document_embedding


def store_document_chunks(
    db: Session,
    chunks: list[dict]
) -> list[DocumentChunk]:
    """Generate embeddings and store document chunks in PostgreSQL using pgvector."""
    if not chunks:
        return []

    # Ensure all chunks belong to the same document
    sources = {chunk["source"] for chunk in chunks}
    if len(sources) != 1:
        raise ValueError("Chunks must belong to one source document")

    source = chunks[0]["source"]
    records = []

    for chunk in chunks:
        embedding = generate_document_embedding(chunk["text"])
        record = DocumentChunk(
            content=chunk["text"],
            source=chunk["source"],
            page=chunk["page"],
            sections=chunk["sections"],
            chunk_index=chunk["chunk_index"],
            embedding=embedding
        )
        records.append(record)

    try:
        # Replace previously stored chunks from this document
        db.query(DocumentChunk).filter(
            DocumentChunk.source == source
        ).delete(synchronize_session=False)

        db.add_all(records)
        db.commit()
        return records

    except Exception:
        db.rollback()
        raise


from sqlalchemy.orm import Session

from models.document_chunk import DocumentChunk
from services.rag.embedding_service import generate_query_embedding


def search_similar_chunks(
    db: Session,
    question: str,
    top_k: int = 3
) -> list[dict]:
    """Retrieve the most relevant document chunks using cosine similarity."""
    if not question or not question.strip():
        raise ValueError("Question cannot be empty")

    if top_k <= 0:
        raise ValueError("top_k must be positive")

    query_embedding = generate_query_embedding(question)
    distance = DocumentChunk.embedding.cosine_distance(query_embedding)

    results = (
        db.query(DocumentChunk, distance.label("distance"))
        .order_by(distance)
        .limit(top_k)
        .all()
    )

    chunks = []
    for record, score in results:
        similarity = 1.0 - float(score)
        chunks.append({
            "chunk_id": record.id,
            "source": record.source,
            "page": record.page,
            "sections": record.sections,
            "chunk_index": record.chunk_index,
            "content": record.content,
            "similarity_score": round(similarity, 4)
        })

    return chunks


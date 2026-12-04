import math
from google import genai
from google.genai import types

from config import Config

MODEL_NAME = "gemini-embedding-001"
EMBEDDING_DIMENSION = 768

_client = None


def get_client():
    """Create the Gemini client when first required."""
    global _client
    if _client is None:
        api_key = Config.GEMINI_API_KEY
        if not api_key:
            raise ValueError("Valid GEMINI_API_KEY not configured.")
        _client = genai.Client(api_key=api_key)
    return _client


def normalize_embedding(values: list[float]) -> list[float]:
    """Normalize a vector to unit length."""
    magnitude = math.sqrt(sum(value ** 2 for value in values))
    if magnitude == 0:
        raise ValueError("Cannot normalize a zero vector")
    return [value / magnitude for value in values]


def generate_embedding(
    text: str,
    task_type: str = "RETRIEVAL_DOCUMENT"
) -> list[float]:
    """Generate an embedding for a document or query."""
    if not text or not text.strip():
        raise ValueError("Text cannot be empty")

    client = get_client()
    response = client.models.embed_content(
        model=MODEL_NAME,
        contents=text,
        config=types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=EMBEDDING_DIMENSION
        )
    )

    embedding = response.embeddings[0].values
    if len(embedding) != EMBEDDING_DIMENSION:
        raise ValueError(
            f"Expected {EMBEDDING_DIMENSION} dimensions, "
            f"received {len(embedding)}"
        )
    return normalize_embedding(embedding)


def generate_document_embedding(text: str) -> list[float]:
    """Generate an embedding for an HR policy chunk."""
    return generate_embedding(text, task_type="RETRIEVAL_DOCUMENT")


def generate_query_embedding(text: str) -> list[float]:
    """Generate an embedding for an employee question."""
    return generate_embedding(text, task_type="QUESTION_ANSWERING")


from pathlib import Path

from config import Config, POLICIES_DIR
from services.rag.chunker import chunk_document
from services.rag.document_loader import load_document
from services.rag.text_processor import clean_text
from services.rag.vector_store import store_document_chunks
from utils.database import SessionLocal


def get_policy_files() -> list[str]:
    """Discover all supported policy files in documents/policies/."""
    supported_extensions = {".txt", ".pdf", ".docx"}
    if not POLICIES_DIR.exists():
        return []
    return sorted(
        str(f) for f in POLICIES_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in supported_extensions
    )


POLICY_FILES = get_policy_files()


def ingest_policies(files: list[str] | None = None):
    target_files = files or get_policy_files()
    if not target_files:
        print("No policy documents found in documents/policies/.")
        return

    db = SessionLocal()

    try:
        for file_path in target_files:
            print("\n" + "=" * 55)
            print(f"PROCESSING: {file_path}")
            print("=" * 55)

            if not Path(file_path).exists():
                print(f"File not found: {file_path}")
                continue

            # 1. Load document
            documents = load_document(file_path)
            all_chunks = []

            for document in documents:
                # 2. Clean extracted text
                cleaned_text = clean_text(document["text"])

                # 3. Split document into chunks
                chunks = chunk_document(
                    text=cleaned_text,
                    source=document["source"],
                    page=document["page"],
                    chunk_size=100,
                    overlap=20
                )
                all_chunks.extend(chunks)

            if not all_chunks:
                print("No content found. Skipping document.")
                continue

            # 4. Generate embeddings and store chunks
            stored_chunks = store_document_chunks(
                db=db,
                chunks=all_chunks
            )

            print(f"Chunks created: {len(all_chunks)}")
            print(f"Chunks stored: {len(stored_chunks)}")
            print(f"Successfully processed: {file_path}")

        print("\nAll policy documents processed successfully!")

    except Exception as error:
        db.rollback()
        print(f"\nIngestion failed: {error}")
        raise

    finally:
        db.close()


if __name__ == "__main__":
    ingest_policies()

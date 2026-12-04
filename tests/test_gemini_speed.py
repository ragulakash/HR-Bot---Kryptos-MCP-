import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import Config
from services.rag.embedding_service import get_client

MODEL = Config.GEMINI_GENERATION_MODEL

client = get_client()

print(f"Testing model: {MODEL}", flush=True)

start = time.perf_counter()

try:
    response = client.models.generate_content(
        model=MODEL,
        contents="Reply with exactly one word: OK",
        config={
            "max_output_tokens": 16
        }
    )

    elapsed = time.perf_counter() - start

    print("\nResponse:", response.text)
    print(f"Generation time: {elapsed:.2f} seconds")

except Exception as error:
    print("\nModel test failed:")
    print(type(error).__name__, str(error))

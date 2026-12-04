import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def test_api_endpoints():
    print("\n" + "=" * 60)
    print("TEST: FastAPI Chat, Health & System Endpoints")
    print("=" * 60)

    # 1. Health check
    res_health = client.get("/health")
    print("Health response:", res_health.json())
    assert res_health.status_code == 200
    assert res_health.json().get("status") in ["healthy", "degraded"]

    # 2. Home endpoint serves UI
    res_home = client.get("/")
    assert res_home.status_code == 200
    print("Home endpoint status:", res_home.status_code)

    # 3. Status endpoint
    res_status = client.get("/api/status")
    print("API status response:", res_status.json())
    assert res_status.status_code == 200
    assert "capabilities" in res_status.json()

    # 4. Chat validation error test (empty message should return 422)
    res_chat_invalid = client.post("/chat/", json={"message": ""})
    print("Empty message status code (expected 422):", res_chat_invalid.status_code)
    assert res_chat_invalid.status_code == 422

    print("\n" + "=" * 60)
    print("FASTAPI ENDPOINTS TEST PASSED!")
    print("=" * 60)


if __name__ == "__main__":
    test_api_endpoints()

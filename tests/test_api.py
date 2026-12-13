from fastapi.testclient import TestClient

from hakeem.config import Settings
from hakeem.main import create_app


class FakeLLM:
    async def complete(self, messages):
        return "This is an informational response. [S1]"

    async def close(self):
        return None


def test_health_chat_and_document_search(tmp_path):
    settings = Settings(
        database_path=str(tmp_path / "hakeem.sqlite3"),
        llm_model="test-model",
    )
    app = create_app(settings=settings, llm_client=FakeLLM())

    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/readyz").status_code == 200

        document = client.post(
            "/api/v1/documents",
            json={
                "title": "Local health guide",
                "source": "guide.md",
                "content": "Hypertension means persistently elevated blood pressure.",
            },
        )
        assert document.status_code == 200

        chat = client.post(
            "/api/v1/chat",
            json={"text": "What does hypertension mean?"},
        )
        assert chat.status_code == 200
        assert chat.json()["response"].startswith("This is an informational response")
        assert chat.json()["sources"][0]["id"] == "S1"


def test_api_key_protects_endpoints(tmp_path):
    settings = Settings(
        database_path=str(tmp_path / "secured.sqlite3"),
        api_key="test-secret",
    )
    app = create_app(settings=settings, llm_client=FakeLLM())

    with TestClient(app) as client:
        denied = client.post("/api/v1/chat", json={"text": "hello"})
        assert denied.status_code == 401
        allowed = client.post(
            "/api/v1/chat",
            headers={"Authorization": "Bearer test-secret"},
            json={"text": "hello"},
        )
        assert allowed.status_code == 200

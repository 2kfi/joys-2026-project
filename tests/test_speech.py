from fastapi.testclient import TestClient

from hakeem.config import Settings
from hakeem.main import create_app


class FakeLLM:
    async def complete_turn(self, messages, tools=None):
        return {"content": "This is an informational response.", "tool_calls": []}

    async def close(self):
        return None


def test_tts_reports_missing_optional_voice(tmp_path):
    app = create_app(
        settings=Settings(database_path=str(tmp_path / "voice.sqlite3"), api_key="key"),
        llm_client=FakeLLM(),
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/voice/speak",
            headers={"Authorization": "Bearer key"},
            json={"text": "Hello"},
        )
        assert response.status_code == 503
        assert "PIPER_MODEL_PATH" in response.json()["detail"]

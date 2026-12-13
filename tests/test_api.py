from fastapi.testclient import TestClient

from hakeem.config import Settings
from hakeem.main import create_app


class FakeLLM:
    def __init__(self):
        self.calls = 0

    async def complete_turn(self, messages, tools=None):
        self.calls += 1
        return {"content": "This is an informational response.", "tool_calls": []}

    async def complete(self, messages):
        return "This is an informational response."

    async def close(self):
        return None


def test_health_chat_sessions_and_documents(tmp_path):
    settings = Settings(
        database_path=str(tmp_path / "hakeem.sqlite3"),
        api_key="test-secret",
        llm_model="test-model",
    )
    app = create_app(settings=settings, llm_client=FakeLLM())

    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/readyz").status_code == 200
        headers = {"Authorization": "Bearer test-secret"}

        document = client.post(
            "/api/v1/documents",
            headers=headers,
            json={
                "title": "Local health guide",
                "source": "guide.md",
                "content": "Hypertension means persistently elevated blood pressure.",
            },
        )
        assert document.status_code == 200

        chat = client.post(
            "/api/v1/chat",
            headers=headers,
            json={"text": "What does hypertension mean?"},
        )
        assert chat.status_code == 200
        assert chat.json()["response"].startswith("This is an informational response")
        assert chat.json()["sources"][0]["id"] == "S1"

        session_id = chat.json()["session_id"]
        assert client.get("/api/v1/sessions", headers=headers).json()["sessions"][0]["id"] == session_id
        assert client.get(
            f"/api/v1/sessions/{session_id}/messages", headers=headers
        ).status_code == 200
        assert client.delete(
            f"/api/v1/sessions/{session_id}", headers=headers
        ).json() == {"deleted": True}


def test_api_key_protects_endpoints_and_issues_device_tokens(tmp_path):
    settings = Settings(
        database_path=str(tmp_path / "secured.sqlite3"),
        api_key="test-secret",
    )
    app = create_app(settings=settings, llm_client=FakeLLM())

    with TestClient(app) as client:
        denied = client.post("/api/v1/chat", json={"text": "hello"})
        assert denied.status_code == 401
        token_response = client.post(
            "/api/v1/auth/token",
            json={"api_key": "test-secret", "device_id": "android-1"},
        )
        assert token_response.status_code == 200
        token = token_response.json()["access_token"]
        allowed = client.post(
            "/api/v1/chat",
            headers={"Authorization": "Bearer " + token},
            json={"text": "hello"},
        )
        assert allowed.status_code == 200


def test_phone_tool_permission_defaults_to_disabled(tmp_path):
    settings = Settings(
        database_path=str(tmp_path / "devices.sqlite3"),
        api_key="test-secret",
    )
    app = create_app(settings=settings, llm_client=FakeLLM())

    with TestClient(app) as client:
        token = client.post(
            "/api/v1/auth/token",
            json={"api_key": "test-secret", "device_id": "phone-1"},
        ).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}

        with client.websocket_connect(f"/api/v1/connect?token={token}") as ws:
            assert ws.receive_json()["type"] == "connected"
            ws.send_json({
                "type": "connect",
                "capabilities": ["gps"],
                "tools": [{
                    "name": "get_location",
                    "description": "Return this device's approximate location",
                    "input_schema": {"type": "object", "properties": {}, "required": []},
                }],
            })
            registered = ws.receive_json()
            assert registered["registered_tools"] == ["get_location"]

            tools = client.get("/api/v1/devices/phone-1/tools", headers=headers).json()["tools"]
            assert tools[0]["enabled"] is False
            permission = client.put(
                "/api/v1/devices/phone-1/tools/get_location/permission",
                headers=headers,
                json={"enabled": True},
            )
            assert permission.status_code == 200
            assert permission.json()["enabled"] is True
            assert client.get("/api/v1/devices", headers=headers).json()["devices"][0]["connected"]

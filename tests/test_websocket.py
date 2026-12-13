from fastapi.testclient import TestClient

from hakeem.config import Settings
from hakeem.main import create_app


class ToolCallingLLM:
    def __init__(self):
        self.turn = 0

    async def complete_turn(self, messages, tools=None):
        if self.turn == 0 and tools and any(
            item["function"]["name"] == "phone_get_location" for item in tools
        ):
            self.turn += 1
            return {
                "content": "",
                "tool_calls": [{
                    "id": "call-location",
                    "type": "function",
                    "function": {"name": "phone_get_location", "arguments": "{}"},
                }],
            }
        self.turn += 1
        return {"content": "The phone reports Amman.", "tool_calls": []}

    async def close(self):
        return None


def test_websocket_text_request_can_call_enabled_phone_tool(tmp_path):
    settings = Settings(
        database_path=str(tmp_path / "ws.sqlite3"),
        api_key="test-secret",
    )
    app = create_app(settings=settings, llm_client=ToolCallingLLM())

    with TestClient(app) as client:
        token = client.post(
            "/api/v1/auth/token",
            json={"api_key": "test-secret", "device_id": "phone-1"},
        ).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}

        with client.websocket_connect(f"/api/v1/connect?token={token}") as ws:
            ws.receive_json()
            ws.send_json({
                "type": "connect",
                "capabilities": ["gps"],
                "tools": [{
                    "name": "get_location",
                    "description": "Return this device's location",
                    "input_schema": {"type": "object", "properties": {}, "required": []},
                }],
            })
            ws.receive_json()
            client.put(
                "/api/v1/devices/phone-1/tools/get_location/permission",
                headers=headers,
                json={"enabled": True},
            )

            ws.send_json({"type": "text", "text": "Where am I?"})
            tool_request = ws.receive_json()
            assert tool_request["type"] == "tool_request"
            assert tool_request["tool_name"] == "get_location"
            ws.send_json({
                "type": "tool_response",
                "correlation_id": tool_request["correlation_id"],
                "result": {"city": "Amman"},
            })
            response = ws.receive_json()
            assert response["type"] == "response"
            assert response["text"] == "The phone reports Amman."

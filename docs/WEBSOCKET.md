# Phone WebSocket Protocol

Connect to \`/api/v1/connect?token=...\` using a short-lived token issued by \`POST /api/v1/auth/token\`.

## Registration

The first client message must register capabilities and tool definitions:

\`\`\`json
{
  "type": "connect",
  "capabilities": ["gps"],
  "tools": [
    {
      "name": "get_location",
      "description": "Return the phone's current location",
      "input_schema": {
        "type": "object",
        "properties": {},
        "required": []
      }
    }
  ]
}
\`\`\`

The server stores the tool definition in SQLite with \`enabled=false\`. The user must explicitly enable it using:

\`\`\`http
PUT /api/v1/devices/{device_id}/tools/{tool_name}/permission
Authorization: Bearer <device-token>
Content-Type: application/json

{"enabled": true}
\`\`\`

Only enabled tools are exposed to the model. A tool is prefixed with \`phone_\` in the model schema to avoid collisions with built-in tools. The server routes the call back to the device using the original registered name.

## Client messages

- \`heartbeat\`: refreshes the device's last-seen timestamp.
- \`text\`: accepts \`text\`, optional \`session_id\`, and optional \`speak\`.
- \`audio\`: accepts base64 encoded audio in \`data\`, optional \`session_id\`, and optional \`speak\`.
- \`tool_response\`: returns \`correlation_id\`, \`result\`, and optionally \`error\`.
- \`disconnect\`: closes the logical session.

## Server messages

- \`connected\`: initial connection and registration acknowledgements.
- \`heartbeat_ack\`: heartbeat received.
- \`response\`: transcript, text, source metadata, session ID, and optional base64 audio.
- \`tool_request\`: correlation ID, original tool name, and parameters.
- \`error\`: a bounded, user-readable error message.

## Operational limits

- Up to 32 tool declarations per device.
- Tool argument schemas are limited to 8 KiB each.
- Audio payloads are limited to 25 MiB.
- Tool requests have a configurable timeout.
- The connection registry and pending request futures are in process memory. Run one Uvicorn worker; this design does not provide multi-replica routing or delivery guarantees.

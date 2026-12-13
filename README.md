# Hakeem

Hakeem is a local-first bilingual (Arabic/English) voice and health-information assistant. It is one FastAPI application backed by SQLite. It does not require Redis, Neo4j, Qdrant, distributed workers, or MCP.

The original JoYS-2026 research and implementation are preserved in Git history and in [JoYS-2026/](JoYS-2026/README.md). The product direction and scope for this rewrite are in [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md). The complete component architecture, runtime flows, storage model, API surface, trust boundaries, and deployment behavior are documented in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## What works

- Persistent conversations with session ownership checks.
- Local document storage and SQLite FTS5 retrieval with source passages.
- OpenAI-compatible local model inference, including bounded function/tool calls.
- Built-in safe calculator and timezone-aware clock.
- Authenticated phone WebSocket connections with capabilities and optional phone-provided tools.
- Phone tools are disabled by default and must be explicitly enabled.
- Optional faster-whisper transcription and Piper speech synthesis, with separate Arabic and English voice paths.
- One Compose service and one SQLite database.

## Run locally

Python 3.11+ is recommended.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# For local model inference, use a llama.cpp server on port 8081.
uvicorn hakeem.main:app --env-file .env --host 127.0.0.1 --port 8080
```

Start the model server separately:

```bash
llama-server -m /path/to/model.gguf --host 127.0.0.1 --port 8081
```

For local host execution, set `LLM_BASE_URL=http://127.0.0.1:8081/v1`.

## Run with Docker Compose

```bash
cp .env.example .env
# Set HAKEEM_API_KEY before exposing beyond loopback.
docker compose up --build -d
```

The HTTP service binds to localhost by default. Compose points the application container at the host's port 8081 using `host.docker.internal`. The model runtime is intentionally not bundled into the application image.

## Authentication

For loopback-only development, an empty `HAKEEM_API_KEY` allows local requests. Before allowing network access, set a long random key and use HTTPS.

The installation API key can be exchanged for a short-lived device token:

```bash
curl -X POST http://127.0.0.1:8080/api/v1/auth/token \\
  -H 'Content-Type: application/json' \\
  -d '{"api_key":"YOUR_INSTALLATION_KEY","device_id":"android-phone"}'
```

Use the returned token as `Authorization: Bearer TOKEN` for HTTP or as `?token=TOKEN` for the WebSocket connection. Tokens expire; request a new one with the installation key.

## API

- `GET /healthz` and `GET /readyz`
- `POST /api/v1/auth/token`
- `POST /api/v1/chat`
- `POST /api/v1/sessions`, `GET /api/v1/sessions`
- `GET /api/v1/sessions/{id}/messages`, `DELETE /api/v1/sessions/{id}`
- `POST /api/v1/documents`, `GET /api/v1/documents`
- `GET /api/v1/documents/search?q=...`, `DELETE /api/v1/documents/{id}`
- `GET /api/v1/devices`
- `GET /api/v1/devices/{device_id}/tools`
- `PUT /api/v1/devices/{device_id}/tools/{tool_name}/permission`
- `POST /api/v1/voice/ask`, `POST /api/v1/voice/speak`
- WebSocket: `/api/v1/connect?token=...`

## Phone WebSocket protocol

After connecting, send a registration message:

```json
{"type":"connect","capabilities":["gps"],"tools":[{"name":"get_location","description":"Return the phone's current location","input_schema":{"type":"object","properties":{},"required":[]}}]}
```

The server records phone tools as disabled. The user must explicitly grant each tool permission through the HTTP permission endpoint before the model can call it.

Supported client messages:

- `heartbeat`
- `text` with `text` and optional `session_id`
- `audio` with base64 WAV data in `data`
- `tool_response` with `correlation_id`, `result`, and optional `error`
- `disconnect`

Server messages include `connected`, `heartbeat_ack`, `response`, `tool_request`, and `error`. Phone tool requests have a correlation ID and a bounded timeout.

The in-memory connection hub requires one Uvicorn worker. Do not run multiple application workers or replicas; this branch intentionally does not implement distributed WebSocket routing.

## Optional voice dependencies

The base image does not download speech models. Install faster-whisper separately to enable speech recognition. Install Piper separately and set `PIPER_MODEL_PATH` for one fallback voice, or `PIPER_MODEL_PATH_AR` and `PIPER_MODEL_PATH_EN` for separate language voices. Text chat continues to work without either speech engine.

## Data, privacy, and medical safety

- SQLite defaults to `./data/hakeem.sqlite3`.
- Documents and conversations are stored locally.
- The configured model endpoint receives user prompts. With a local llama.cpp endpoint, prompts stay on your machine/network.
- Protect the database and its backups as sensitive data.
- Hakeem is experimental health-information software, not a medical device or substitute for a clinician. It must not be used to diagnose, prescribe, or delay urgent care. Model responses and retrieved references can be wrong; clinical validation has not been performed.

## Development

```bash
pip install -r requirements-dev.txt
pytest -q
```

The design rule is simple: add infrastructure only when a measured requirement justifies the operational cost.

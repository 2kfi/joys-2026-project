# Hakeem

Hakeem is a small, local-first voice and medical-information assistant. The application is deliberately a single FastAPI service with SQLite storage and an OpenAI-compatible model endpoint. It does not require Redis, Neo4j, Qdrant, a worker cluster, or MCP.

The original JoYS-2026 research and implementation are preserved in the Git history and in [JoYS-2026/](JoYS-2026/README.md). This branch is the clean implementation.

## What runs

- FastAPI handles the API and request lifecycle.
- SQLite stores sessions, conversation history, and source documents.
- SQLite FTS5 provides simple lexical document retrieval.
- A local llama.cpp server (or another OpenAI-compatible endpoint) provides model inference.
- Speech recognition and speech synthesis are optional integrations, not mandatory infrastructure.

## Run locally

Python 3.11+ is recommended.

\`\`\`bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# For a model server running directly on this machine, use:
# LLM_BASE_URL=http://127.0.0.1:8081/v1
uvicorn hakeem.main:app --env-file .env --host 127.0.0.1 --port 8080
\`\`\`

Start a local OpenAI-compatible model server separately. For llama.cpp, the command is typically:

\`\`\`bash
llama-server -m /path/to/model.gguf --host 127.0.0.1 --port 8081
\`\`\`

Configure the endpoint and model in \`.env\`. The default is \`http://127.0.0.1:8081/v1\`.

## Run with Docker Compose

\`\`\`bash
cp .env.example .env
docker compose up --build -d
\`\`\`

The Compose service binds to localhost by default. The model runtime is intentionally not bundled into the application container; run it on the host or point \`LLM_BASE_URL\` at an existing compatible endpoint.

## API

- \`GET /healthz\` — liveness.
- \`GET /readyz\` — database readiness.
- \`POST /api/v1/chat\` — send a text message.
- \`POST /api/v1/documents\` — add a text/Markdown reference document.
- \`GET /api/v1/documents/search?q=...\` — search indexed reference documents.
- \`GET /api/v1/sessions/{session_id}/messages\` — read conversation history.
- \`POST /api/v1/voice/ask\` — transcribe uploaded audio, then answer.
- \`POST /api/v1/voice/speak\` — synthesize a WAV response from text.

Example chat request:

\`\`\`bash
curl -X POST http://127.0.0.1:8080/api/v1/chat \\
  -H 'Content-Type: application/json' \\
  -d '{"text":"What is hypertension?","session_id":null}'
\`\`\`

Example document request:

\`\`\`bash
curl -X POST http://127.0.0.1:8080/api/v1/documents \\
  -H 'Content-Type: application/json' \\
  -d '{"title":"Example guide","source":"local-guide.md","content":"Document text goes here."}'
\`\`\`

When \`HAKEEM_API_KEY\` is set, protected endpoints require \`Authorization: Bearer <key>\`. Do not expose the service to an untrusted network without authentication and HTTPS.

## Optional speech support

The base installation does not load speech models. Install the optional STT package with:

\`\`\`bash
pip install faster-whisper
\`\`\`

Set \`STT_MODEL\`, \`STT_DEVICE\`, and \`STT_COMPUTE_TYPE\` to suit the hardware. The TTS endpoint uses the Piper CLI; install Piper separately and set \`PIPER_MODEL_PATH\` to a compatible voice model.

## Data and privacy

- The SQLite database defaults to \`./data/hakeem.sqlite3\`.
- Uploaded documents are stored in that database; no third-party indexing service is involved.
- Model requests go to \`LLM_BASE_URL\`. With a local llama.cpp server, prompts stay on the local machine.
- Back up the database file while the application is stopped, or use SQLite's online backup facilities.

## Medical safety

Hakeem is an experimental health-information assistant, not a medical device and not a substitute for a licensed clinician. It must not be used to make diagnoses, select treatments, or delay urgent care. The model is instructed to communicate uncertainty and use retrieved source references where available, but generated answers can still be wrong. Validate the complete system with qualified clinical reviewers before any real-world healthcare use.

## Development

\`\`\`bash
pip install -r requirements-dev.txt
pytest -q
\`\`\`

The design rule is simple: add infrastructure only when a measured requirement justifies the operational cost.

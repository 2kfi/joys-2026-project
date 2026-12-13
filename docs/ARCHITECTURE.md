# Hakeem — Architecture and Data Flow

This document describes the implementation in the minimal local-first rewrite. The detailed companion pack contains expanded explanations and editable Mermaid diagrams.

## 1. At a glance

Hakeem is one FastAPI application backed by SQLite. It accepts text or audio, loads conversation context and matching local reference passages, calls an OpenAI-compatible model endpoint, optionally executes bounded tools, stores the final answer, and may synthesize speech.

The application does not require Redis, Neo4j, Qdrant, distributed workers, or MCP.

### Component map

- **Client:** Android, browser, or CLI. Sends text/audio and receives responses.
- **FastAPI:** HTTP routes, WebSocket endpoint, validation, authentication dependency, and application lifecycle.
- **Assistant:** conversation/history loading, local retrieval, model prompting, bounded tool loop, and response persistence.
- **SQLite:** sessions, messages, source documents, device declarations, tool permissions, and FTS5 chunks.
- **Model endpoint:** separate OpenAI-compatible chat-completions API, such as a local llama.cpp server.
- **Speech:** optional faster-whisper transcription and Piper synthesis.
- **DeviceHub:** in-memory registry for connected phones and pending tool-call futures.

## 2. Text request: end-to-end flow

1. Client sends POST /api/v1/chat with text and an optional session ID.
2. FastAPI resolves the local principal. If HAKEEM_API_KEY is set, HTTP accepts the installation bearer key or a valid short-lived device token. If it is empty, authentication is disabled for local development.
3. Assistant validates non-empty text and the configured message-size limit.
4. SQLite creates a session or verifies that the supplied session belongs to the current owner.
5. Assistant loads up to 12 recent user/assistant messages.
6. SQLite FTS5 searches up to 5 matching document chunks.
7. Assistant constructs the model context from the system policy, retrieved passages, recent history, and the current message.
8. The user message is saved to SQLite before calling the model.
9. Built-in tools and explicitly enabled phone tools are described to the model.
10. The model endpoint returns text or tool calls. Tool calls are executed sequentially, bounded by configured round/call limits.
11. The final assistant message is saved and returned with session ID, model name, source excerpts, and the number of tool calls.

A model failure after step 8 can leave a saved user message without an assistant reply. The current implementation does not provide idempotent retries.

## 3. Retrieval flow

Document ingestion stores the complete document and then splits normalized text into character-based chunks. Defaults are 1,400 characters with 180 characters of overlap. Each chunk is inserted into SQLite FTS5 with the document ID, title, source, and content.

At query time, the code extracts up to 24 Latin/digit/underscore or Arabic Unicode-block terms, joins them with OR, and ranks matches using SQLite BM25. Chat includes up to five chunks in the model context. Per-answer labels such as [S1] and [S2] are assigned in retrieval order.

**Citation limitation:** the model is instructed to cite supporting passages, and Hakeem returns the retrieved excerpts, but the application does not independently verify citation IDs or claim-to-source entailment. This is not a clinical evidence verifier.

## 4. Voice flow

### Audio to answer

- HTTP endpoint: POST /api/v1/voice/ask.
- Maximum uploaded audio: 25 MiB.
- faster-whisper is loaded lazily and cached per application process.
- STT_LANGUAGE can force a language; otherwise faster-whisper detects it.
- Transcript goes through the same assistant pipeline as text.
- A multipart speak flag can request Piper audio in the same response.

### Answer to audio

- HTTP endpoint: POST /api/v1/voice/speak.
- Explicit language ar/en selects the corresponding voice path.
- Otherwise language is estimated using the proportion of Arabic-script letters.
- PIPER_MODEL_PATH_AR and PIPER_MODEL_PATH_EN override the common PIPER_MODEL_PATH fallback.
- Piper runs as a subprocess and returns WAV audio.

The language heuristic is basic. WebSocket audio is a single base64-encoded message, not continuous audio streaming.

## 5. Tool system

Built-in tools:
- **get_time:** returns the current time for an IANA timezone.
- **calculator:** evaluates a restricted arithmetic AST; it does not execute Python code.

Phone tools:
1. Phone connects to /api/v1/connect using a short-lived device token when auth is enabled.
2. First WebSocket message registers capabilities and tool schemas.
3. The server stores declarations as disabled.
4. User explicitly enables a tool through the HTTP permission endpoint.
5. Only enabled tools for the current device are exposed to the model, under a phone_ prefix.
6. A model tool call creates a correlation ID; DeviceHub sends tool_request to the phone and awaits tool_response.
7. The result is added to the in-flight model context and the model continues.

Tool declarations are bounded by count and schema size. Changing a tool description or schema revokes the previous permission. The server is not a full JSON Schema argument validator; device clients must validate arguments again and confirm sensitive operations.

## 6. Storage model

| Table | Purpose |
|---|---|
| sessions | Session ID, local owner ID, device ID, created time |
| messages | Final user/assistant messages |
| documents | Original document body and metadata |
| document_chunks | FTS5 searchable chunks |
| devices | Declared capabilities and last-seen time |
| device_tools | Tool description/schema and enabled flag |

Conversation messages are persisted; intermediate model tool-call messages and results are not separately written as message rows. Live WebSocket connections, pending tool futures, and the Whisper cache exist only in process memory.

The current schema is installation-wide: the token subject is local, and documents are shared across the installation. It is not a multi-user tenant database.

## 7. API map

| Method | Path | Purpose |
|---|---|---|
| GET | /healthz | Process liveness |
| GET | /readyz | SQLite readiness |
| POST | /api/v1/auth/token | Exchange installation key for short-lived device token |
| POST | /api/v1/chat | Text chat |
| POST / GET | /api/v1/sessions | Create/list sessions |
| GET / DELETE | /api/v1/sessions/{id} | Read history/delete session |
| POST / GET / DELETE | /api/v1/documents | Add/list/delete documents |
| GET | /api/v1/documents/search | FTS5 search |
| GET | /api/v1/devices | List devices and connection status |
| GET | /api/v1/devices/{device_id}/tools | Inspect device tool declarations |
| PUT | /api/v1/devices/{device_id}/tools/{tool_name}/permission | Enable/disable a phone tool |
| POST | /api/v1/voice/ask | Transcribe and answer |
| POST | /api/v1/voice/speak | Synthesize WAV |
| WS | /api/v1/connect | Phone connection and tool bridge |

## 8. Security and trust boundaries

- When API authentication is enabled, HTTP bearer authentication accepts the installation key or a signed HMAC-SHA256 device token. WebSockets require the short-lived token; do not put the installation key in a URL.
- Token lifetime is clamped to 60–86,400 seconds. There is no token revocation or refresh-token rotation.
- Phone tools start disabled and require explicit permission.
- The current code places retrieved document passages in a separate system-role message even though the prompt labels them untrusted. This is a prompt-injection hardening concern and should be addressed before ingesting arbitrary third-party documents.
- The database is not application-encrypted. Protect its directory and backups.
- A remote model endpoint receives prompt content. Use a local endpoint when prompts must stay on the local network.
- Prompt instructions against diagnosis/prescribing are not a deterministic clinical safety system. No clinical validation is claimed.

## 9. Deployment topology and hard limits

Default Compose deployment:
- One Hakeem container, exposed on host loopback port 8080.
- SQLite persisted under ./data.
- Optional voice models mounted read-only under ./models.
- Model endpoint runs separately and is reached through host.docker.internal:8081.
- Health check calls /healthz.

**Run one Uvicorn worker and one application replica.** DeviceHub and pending tool futures are process-local. There is no cross-worker routing, failover, or durable replay for phone calls.

The model runtime and speech weights are not bundled in the application image. CI verifies the Python tests and builds the container, but it does not run a real MedGemma model or physical device/audio integration.

## 10. Known limitations and engineering follow-ups

1. Isolate retrieved passages from system instructions and add prompt-injection regression tests.
2. Add full JSON Schema validation for phone tool arguments and phone-side confirmation for sensitive actions.
3. Add rate limits and a token revocation strategy.
4. Add opt-in integration tests against a real local model runtime.
5. Test Arabic/English Whisper and Piper voices on target hardware.
6. Evaluate Arabic retrieval normalization and citation quality before introducing vector search.
7. Freeze and test the phone WebSocket protocol before reconnecting the Android client.

Related docs: PRODUCT_SPEC.md and WEBSOCKET.md. The complete artifact pack expands each section and includes Mermaid source diagrams.

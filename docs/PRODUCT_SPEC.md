# Hakeem — Product Specification

## Product

Hakeem is a local-first, bilingual (Arabic/English) voice and health-information assistant. A person can talk or type, receive a response, use explicitly enabled capabilities on their own connected phone, and consult a locally maintained reference library.

Hakeem is experimental health-information software. It is not a medical device, diagnostic system, prescriber, or replacement for qualified medical care.

## Main user experience

1. A phone or browser connects to the Hakeem API.
2. The person sends text or audio.
3. Audio is transcribed locally with faster-whisper when installed.
4. Hakeem uses conversation history and matching local references.
5. The model may use built-in utilities or a phone capability the user has explicitly enabled.
6. The response is returned as text, with optional locally generated Piper audio.

Text-only operation must remain available when speech models are not installed.

## Required capabilities

### Conversation and identity

- Persistent conversations and bounded message history.
- Device identity for WebSocket clients.
- Session ownership checks; one account must not read or delete another account's sessions.
- Short-lived device access tokens issued using the installation API key.
- API key and JWT secrets must never be logged.

### Voice and languages

- Arabic and English input.
- faster-whisper as an optional local dependency.
- Piper as an optional local dependency.
- Text-only fallback if either speech engine is unavailable.
- No speech models or model weights bundled in the application image.

### Tools

- A small built-in tool set.
- Device tools declared by the connected client.
- Device tools are disabled by default and require an explicit permission grant.
- Device calls use request IDs, bounded timeouts, and return their result to the model.
- No arbitrary OpenAPI ingestion or implicit remote tool execution.

### Knowledge retrieval

- Local document storage.
- SQLite FTS5 retrieval as the default.
- Source passages returned with stable per-answer citation labels.
- Retrieved documents are untrusted evidence, never system instructions.
- Say when the local library does not contain enough evidence.
- Vector retrieval and reranking may be added only when evaluation shows a benefit.

## Architecture constraints

- One FastAPI application.
- SQLite for durable state and FTS5.
- One in-process WebSocket connection hub.
- One Uvicorn worker for the in-memory phone connection hub.
- One Docker Compose service and one application image.
- Model inference is delegated to an OpenAI-compatible endpoint.
- No mandatory Redis, Neo4j, Qdrant, Kubernetes, or distributed workers.

## Explicit non-goals for this PR

- Multi-node failover or horizontal scaling.
- Android application UI and release packaging.
- Real-time audio streaming or wake-word detection.
- Remote MCP server discovery and OpenAPI ingestion.
- Clinical validation, diagnosis, triage automation, or prescribing.

## Safety and privacy

- Authentication protects chat, documents, sessions, and device-management endpoints when an API key is configured.
- Device tools start disabled and are only offered to the model after an explicit grant.
- Health information is sensitive: deployment operators must protect the database and backups.
- Local inference keeps prompts on the local network only when the configured model endpoint is actually local.
- Do not expose the service to an untrusted network without authentication and HTTPS.

## Acceptance criteria

- The application starts with only the base Python dependencies.
- Text chat and local FTS retrieval work without network services except the configured model endpoint.
- Session ownership is enforced and covered by tests.
- JWT issuance and validation are tested.
- Built-in calculator evaluation rejects code execution and excessive expressions.
- Phone tools require a permission grant and time out cleanly.
- Voice endpoints return actionable errors when optional speech dependencies are missing.
- GitHub Actions passes on the pull-request head.

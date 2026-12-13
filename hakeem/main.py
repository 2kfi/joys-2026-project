from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .assistant import answer
from .auth import (
    AuthenticationError, Principal, authenticate_bearer, authenticate_websocket, issue_token,
)
from .config import Settings
from .db import Database
from .devices import DeviceHub
from .llm import LLMClient, LLMError
from .speech import synthesize_speech, transcribe_audio
from .tools import ToolError

logger = logging.getLogger("hakeem")
MAX_AUDIO_BYTES = 25 * 1024 * 1024


class ChatRequest(BaseModel):
    text: str = Field(min_length=1)
    session_id: str | None = None


class DocumentRequest(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    source: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1, max_length=2_000_000)


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=12_000)
    language: str | None = None


class TokenRequest(BaseModel):
    api_key: str = Field(min_length=1, max_length=512)
    device_id: str = Field(min_length=1, max_length=80)


class ToolPermissionRequest(BaseModel):
    enabled: bool


def _validate_phone_tools(tools: list | None) -> list[dict]:
    clean = []
    if not isinstance(tools, list):
        return clean
    for item in tools[:32]:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        description = item.get("description", "")
        schema = item.get("input_schema", {"type": "object", "properties": {}})
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", name):
            continue
        if not isinstance(description, str) or not isinstance(schema, dict):
            continue
        if schema.get("type") != "object" or len(json.dumps(schema)) > 8000:
            continue
        clean.append({
            "name": name,
            "description": description[:500],
            "input_schema": schema,
        })
    return clean


def create_app(settings: Settings | None = None, llm_client: LLMClient | None = None) -> FastAPI:
    configured = settings or Settings.from_env()
    database = Database(configured.database_path)
    device_hub = DeviceHub()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.initialize()
        app.state.database = database
        app.state.llm = llm_client or LLMClient(configured)
        app.state.device_hub = device_hub
        yield
        await app.state.llm.close()

    app = FastAPI(
        title="Hakeem",
        description="Local-first bilingual voice and health-information assistant.",
        version="4.1.0",
        lifespan=lifespan,
    )

    async def current_principal(
        authorization: str | None = Header(default=None),
    ) -> Principal:
        try:
            return authenticate_bearer(authorization, configured)
        except AuthenticationError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    async def process_message(
        principal: Principal, text: str, session_id: str | None, speak: bool = False
    ) -> dict:
        result = await answer(
            text, session_id, database, app.state.llm, configured,
            owner_id=principal.user_id, device_id=principal.device_id,
            device_hub=device_hub,
        )
        audio = None
        if speak and (
            configured.piper_model_path
            or configured.piper_model_path_ar
            or configured.piper_model_path_en
        ):
            audio_bytes = await asyncio.to_thread(synthesize_speech, result["response"], configured)
            audio = base64.b64encode(audio_bytes).decode("ascii")
        result["audio"] = audio
        return result

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz():
        try:
            with database.connect() as connection:
                connection.execute("SELECT 1").fetchone()
            return {"status": "ready"}
        except Exception as exc:
            logger.exception("Readiness check failed")
            raise HTTPException(status_code=503, detail="Database unavailable") from exc

    @app.post("/api/v1/auth/token")
    async def create_token(request: TokenRequest):
        try:
            token, expires_in = issue_token(request.api_key, request.device_id, configured)
        except AuthenticationError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        return {"access_token": token, "token_type": "bearer", "expires_in": expires_in}

    @app.post("/api/v1/chat")
    async def chat(request: ChatRequest, principal: Principal = Depends(current_principal)):
        try:
            return await process_message(principal, request.text, request.session_id)
        except PermissionError as exc:
            raise HTTPException(status_code=404, detail="Session not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (LLMError, ToolError) as exc:
            logger.warning("Assistant request failed: %s", exc)
            raise HTTPException(status_code=502, detail="Assistant request failed") from exc

    @app.post("/api/v1/sessions")
    async def create_session(principal: Principal = Depends(current_principal)):
        session_id = database.create_session(owner_id=principal.user_id, device_id=principal.device_id)
        return {"session_id": session_id}

    @app.get("/api/v1/sessions")
    async def list_sessions(limit: int = 50, principal: Principal = Depends(current_principal)):
        if not 1 <= limit <= 100:
            raise HTTPException(status_code=400, detail="limit must be between 1 and 100")
        return {"sessions": database.list_sessions(principal.user_id, limit)}

    @app.get("/api/v1/sessions/{session_id}/messages")
    async def get_messages(
        session_id: str, limit: int = 20, principal: Principal = Depends(current_principal)
    ):
        if not 1 <= limit <= 100:
            raise HTTPException(status_code=400, detail="limit must be between 1 and 100")
        if not database.session_exists(session_id, principal.user_id):
            raise HTTPException(status_code=404, detail="Session not found")
        return {"session_id": session_id, "messages": database.get_messages(session_id, limit)}

    @app.delete("/api/v1/sessions/{session_id}")
    async def delete_session(
        session_id: str, principal: Principal = Depends(current_principal)
    ):
        if not database.delete_session(session_id, principal.user_id):
            raise HTTPException(status_code=404, detail="Session not found")
        return {"deleted": True}

    @app.post("/api/v1/documents")
    async def add_document(
        request: DocumentRequest, _: Principal = Depends(current_principal)
    ):
        try:
            document_id = database.add_document(request.title, request.source, request.content)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"id": document_id, "title": request.title, "source": request.source}

    @app.get("/api/v1/documents")
    async def list_documents(
        limit: int = 100, _: Principal = Depends(current_principal)
    ):
        if not 1 <= limit <= 500:
            raise HTTPException(status_code=400, detail="limit must be between 1 and 500")
        return {"documents": database.list_documents(limit)}

    @app.get("/api/v1/documents/search")
    async def search_documents(
        q: str = Query(min_length=1, max_length=1000),
        limit: int = 5,
        _: Principal = Depends(current_principal),
    ):
        if not 1 <= limit <= 20:
            raise HTTPException(status_code=400, detail="limit must be between 1 and 20")
        return {"results": database.search_documents(q, limit=limit)}

    @app.delete("/api/v1/documents/{document_id}")
    async def delete_document(document_id: str, _: Principal = Depends(current_principal)):
        if not database.delete_document(document_id):
            raise HTTPException(status_code=404, detail="Document not found")
        return {"deleted": True}

    @app.get("/api/v1/devices")
    async def list_devices(principal: Principal = Depends(current_principal)):
        result = database.list_devices(principal.user_id)
        for item in result:
            item["connected"] = await device_hub.is_connected(item["device_id"])
        return {"devices": result}

    @app.get("/api/v1/devices/{device_id}/tools")
    async def list_device_tools(device_id: str, principal: Principal = Depends(current_principal)):
        if device_id != principal.device_id:
            raise HTTPException(status_code=404, detail="Device not found")
        return {"tools": database.get_device_tools(principal.user_id, device_id, enabled_only=False)}

    @app.put("/api/v1/devices/{device_id}/tools/{tool_name}/permission")
    async def set_tool_permission(
        device_id: str,
        tool_name: str,
        request: ToolPermissionRequest,
        principal: Principal = Depends(current_principal),
    ):
        if device_id != principal.device_id:
            raise HTTPException(status_code=404, detail="Device not found")
        if not database.set_device_tool_permission(
            principal.user_id, device_id, tool_name, request.enabled
        ):
            raise HTTPException(status_code=404, detail="Device tool not found")
        return {"device_id": device_id, "tool_name": tool_name, "enabled": request.enabled}

    @app.post("/api/v1/voice/ask")
    async def voice_ask(
        audio: UploadFile = File(...),
        session_id: str | None = Form(default=None),
        speak: bool = Form(default=False),
        principal: Principal = Depends(current_principal),
    ):
        payload = await audio.read(MAX_AUDIO_BYTES + 1)
        if len(payload) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Audio file exceeds 25 MiB")
        if not payload:
            raise HTTPException(status_code=400, detail="Audio file is empty")
        try:
            transcript = await asyncio.to_thread(transcribe_audio, payload, configured)
            if not transcript:
                raise HTTPException(status_code=422, detail="No speech was recognized")
            return await process_message(principal, transcript, session_id, speak=speak)
        except HTTPException:
            raise
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=404, detail="Session not found") from exc
        except (LLMError, ToolError) as exc:
            raise HTTPException(status_code=502, detail="Assistant request failed") from exc

    @app.post("/api/v1/voice/speak")
    async def voice_speak(
        request: SpeechRequest, _: Principal = Depends(current_principal)
    ):
        try:
            audio = await asyncio.to_thread(
                synthesize_speech, request.text, configured, request.language
            )
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return Response(content=audio, media_type="audio/wav")

    @app.websocket("/api/v1/connect")
    async def websocket_connect(
        websocket: WebSocket,
        token: str | None = Query(default=None),
        device_id: str | None = Query(default=None),
    ):
        try:
            principal = authenticate_websocket(token, device_id, configured)
        except AuthenticationError:
            await websocket.close(code=4401, reason="Unauthorized")
            return
        await websocket.accept()
        await device_hub.register(principal.device_id, websocket)
        tasks: set[asyncio.Task] = set()

        async def send(payload: dict):
            await device_hub.send(principal.device_id, payload)

        async def process_ws_request(text: str, session_id: str | None, speak: bool):
            try:
                result = await process_message(principal, text, session_id, speak=speak)
                await send({
                    "type": "response",
                    "session_id": result["session_id"],
                    "transcript": result["transcript"],
                    "text": result["response"],
                    "sources": result["sources"],
                    "audio": result["audio"],
                })
            except Exception as exc:
                logger.exception("WebSocket request failed")
                try:
                    await send({"type": "error", "message": str(exc)[:300]})
                except Exception:
                    pass

        try:
            await send({"type": "connected", "device_id": principal.device_id})
            first = await asyncio.wait_for(websocket.receive_json(), timeout=10)
            if first.get("type") != "connect":
                await send({"type": "error", "message": "First message must be connect"})
                await websocket.close(code=4400)
                return
            capabilities = first.get("capabilities", [])
            if not isinstance(capabilities, list):
                capabilities = []
            capabilities = [str(value)[:80] for value in capabilities[:64]]
            tools = _validate_phone_tools(first.get("tools", []))
            database.register_device(principal.user_id, principal.device_id, capabilities)
            database.replace_device_tools(principal.user_id, principal.device_id, tools)
            await send({
                "type": "connected",
                "device_id": principal.device_id,
                "registered_tools": [item["name"] for item in tools],
            })

            while True:
                message = await websocket.receive_json()
                if not isinstance(message, dict):
                    await send({"type": "error", "message": "WebSocket messages must be JSON objects"})
                    continue
                kind = message.get("type")
                if kind == "heartbeat":
                    database.register_device(principal.user_id, principal.device_id, capabilities)
                    await send({"type": "heartbeat_ack"})
                elif kind == "tool_response":
                    call_id = message.get("correlation_id") or message.get("tool_call_id")
                    if isinstance(call_id, str):
                        resolved = await device_hub.resolve(
                            principal.device_id,
                            call_id,
                            result=message.get("result"),
                            error=message.get("error"),
                        )
                        if not resolved:
                            await send({"type": "error", "message": "Unknown or expired tool call"})
                elif kind in {"text", "audio"}:
                    session_id = message.get("session_id")
                    if session_id is not None and (
                        not isinstance(session_id, str) or len(session_id) > 80
                    ):
                        await send({"type": "error", "message": "Invalid session_id"})
                        continue
                    speak_value = message.get("speak", kind == "audio")
                    speak = speak_value is True
                    if kind == "text":
                        text = message.get("text", "")
                    else:
                        encoded = message.get("data", "")
                        if not isinstance(encoded, str) or len(encoded) > 2 * MAX_AUDIO_BYTES:
                            await send({"type": "error", "message": "Invalid or oversized audio"})
                            continue
                        try:
                            audio_bytes = base64.b64decode(encoded, validate=True)
                        except (ValueError, TypeError):
                            await send({"type": "error", "message": "Invalid audio encoding"})
                            continue
                        if len(audio_bytes) > MAX_AUDIO_BYTES:
                            await send({"type": "error", "message": "Audio exceeds 25 MiB"})
                            continue
                        try:
                            text = await asyncio.to_thread(transcribe_audio, audio_bytes, configured)
                        except (RuntimeError, ValueError) as exc:
                            await send({"type": "error", "message": str(exc)[:300]})
                            continue
                    if not isinstance(text, str) or not text.strip():
                        await send({"type": "error", "message": "Message text is empty"})
                        continue
                    if len(text) > configured.max_message_chars:
                        await send({"type": "error", "message": "Message is too long"})
                        continue
                    task = asyncio.create_task(process_ws_request(text, session_id, speak))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
                elif kind == "disconnect":
                    break
                else:
                    await send({"type": "error", "message": "Unknown message type"})
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        except Exception:
            logger.exception("WebSocket connection failed")
        finally:
            await device_hub.unregister(principal.device_id, websocket)
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

    return app


app = create_app()

from __future__ import annotations

import asyncio
import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .assistant import answer
from .config import Settings
from .db import Database
from .llm import LLMClient, LLMError
from .speech import synthesize_speech, transcribe_audio

logger = logging.getLogger("hakeem")


class ChatRequest(BaseModel):
    text: str = Field(min_length=1)
    session_id: str | None = None


class DocumentRequest(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    source: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1, max_length=2_000_000)


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=12_000)


def create_app(settings: Settings | None = None, llm_client: LLMClient | None = None) -> FastAPI:
    configured = settings or Settings.from_env()
    database = Database(configured.database_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.initialize()
        app.state.database = database
        app.state.llm = llm_client or LLMClient(configured)
        yield
        await app.state.llm.close()

    app = FastAPI(
        title="Hakeem",
        description="Small, local-first health-information assistant API.",
        version="4.0.0",
        lifespan=lifespan,
    )

    async def require_api_key(authorization: str | None = Header(default=None)) -> None:
        if not configured.api_key:
            return
        supplied = authorization.removeprefix("Bearer ").strip() if authorization else ""
        if not hmac.compare_digest(supplied, configured.api_key):
            raise HTTPException(status_code=401, detail="Invalid or missing API key")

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

    @app.post("/api/v1/chat", dependencies=[Depends(require_api_key)])
    async def chat(request: ChatRequest):
        try:
            return await answer(
                request.text,
                request.session_id,
                database,
                app.state.llm,
                configured,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except LLMError as exc:
            logger.warning("LLM request failed: %s", exc)
            raise HTTPException(status_code=502, detail="Model endpoint unavailable") from exc

    @app.post("/api/v1/documents", dependencies=[Depends(require_api_key)])
    async def add_document(request: DocumentRequest):
        try:
            document_id = database.add_document(request.title, request.source, request.content)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"id": document_id, "title": request.title, "source": request.source}

    @app.get("/api/v1/documents/search", dependencies=[Depends(require_api_key)])
    async def search_documents(q: str = Query(min_length=1, max_length=1000), limit: int = 5):
        if limit < 1 or limit > 20:
            raise HTTPException(status_code=400, detail="limit must be between 1 and 20")
        return {"results": database.search_documents(q, limit=limit)}

    @app.delete("/api/v1/documents/{document_id}", dependencies=[Depends(require_api_key)])
    async def delete_document(document_id: str):
        if not database.delete_document(document_id):
            raise HTTPException(status_code=404, detail="Document not found")
        return {"deleted": True}

    @app.get("/api/v1/sessions/{session_id}/messages", dependencies=[Depends(require_api_key)])
    async def get_messages(session_id: str, limit: int = 20):
        if limit < 1 or limit > 100:
            raise HTTPException(status_code=400, detail="limit must be between 1 and 100")
        return {"session_id": session_id, "messages": database.get_messages(session_id, limit)}

    @app.post("/api/v1/voice/ask", dependencies=[Depends(require_api_key)])
    async def voice_ask(
        audio: UploadFile = File(...),
        session_id: str | None = Form(default=None),
    ):
        payload = await audio.read(25 * 1024 * 1024 + 1)
        if len(payload) > 25 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Audio file exceeds 25 MiB")
        try:
            transcript = await asyncio.to_thread(transcribe_audio, payload, configured)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if not transcript:
            raise HTTPException(status_code=422, detail="No speech was recognized")
        try:
            result = await answer(
                transcript,
                session_id,
                database,
                app.state.llm,
                configured,
            )
            return result
        except LLMError as exc:
            raise HTTPException(status_code=502, detail="Model endpoint unavailable") from exc

    @app.post("/api/v1/voice/speak", dependencies=[Depends(require_api_key)])
    async def voice_speak(request: SpeechRequest):
        try:
            audio = await asyncio.to_thread(synthesize_speech, request.text, configured)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return Response(content=audio, media_type="audio/wav")

    return app


app = create_app()

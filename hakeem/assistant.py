from __future__ import annotations

from .config import Settings
from .db import Database
from .llm import LLMClient


SYSTEM_PROMPT = """You are Hakeem, an experimental health-information assistant.
Communicate clearly in the language used by the person. Do not claim to diagnose,
prescribe, or replace a licensed clinician. Do not recommend changing prescribed
medication. For urgent or potentially life-threatening symptoms, advise the person
to seek urgent professional care rather than attempting to manage the situation
through chat. State uncertainty plainly. Use only the supplied reference passages
as evidence for source-backed claims and cite them using their [S1], [S2] labels.
Never invent citations or claim that a source says something it does not say.
If the references do not contain enough information, say so.
"""


async def answer(
    text: str,
    session_id: str | None,
    db: Database,
    llm: LLMClient,
    settings: Settings,
) -> dict:
    if not text.strip():
        raise ValueError("message cannot be empty")
    if len(text) > settings.max_message_chars:
        raise ValueError("message is too long")

    session_id = db.create_session(session_id)
    history = db.get_messages(session_id, limit=12)
    sources = db.search_documents(text, limit=5)

    context = ""
    source_payload = []
    if sources:
        passages = []
        for index, source in enumerate(sources, start=1):
            label = f"S{index}"
            passages.append(
                f"[{label}] {source['title']} (source: {source['source']})\n{source['content']}"
            )
            source_payload.append({
                "id": label,
                "title": source["title"],
                "source": source["source"],
                "excerpt": source["content"],
            })
        context = (
            "\n\nReference passages (cite only when they support the claim):\n"
            + "\n\n".join(passages)
        )

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend({"role": item["role"], "content": item["content"]} for item in history)
    messages.append({"role": "user", "content": text + context})

    db.add_message(session_id, "user", text)
    response = await llm.complete(messages)
    db.add_message(session_id, "assistant", response)

    return {
        "session_id": session_id,
        "transcript": text,
        "response": response,
        "model": settings.llm_model,
        "sources": source_payload,
    }

from __future__ import annotations

import httpx

from .config import Settings


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = httpx.AsyncClient(timeout=settings.llm_timeout_seconds)

    async def close(self) -> None:
        await self.client.aclose()

    async def complete_turn(
        self, messages: list[dict], tools: list[dict] | None = None
    ) -> dict:
        url = self.settings.llm_base_url + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.settings.llm_api_key:
            headers["Authorization"] = "Bearer " + self.settings.llm_api_key
        payload = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": 0.2,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        try:
            response = await self.client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            message = response.json()["choices"][0]["message"]
            content = message.get("content")
            calls = message.get("tool_calls") or []
            if content is not None and not isinstance(content, str):
                raise LLMError("Model returned an invalid message")
            if not content and not calls:
                raise LLMError("Model returned an empty response")
            return {"content": content or "", "tool_calls": calls}
        except LLMError:
            raise
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError(f"Model request failed: {exc}") from exc

    async def complete(self, messages: list[dict]) -> str:
        result = await self.complete_turn(messages)
        return result["content"]

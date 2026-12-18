import os
from collections.abc import Awaitable, Callable

import httpx


PeerCall = Callable[[str, dict | str, float], Awaitable[dict]]


class PeerError(Exception):
    """A peer did not return a usable ACP response."""


class Services:
    def __init__(self, call: PeerCall | None = None):
        self._call = call

    async def call(self, address: str, payload: dict | str, timeout: float) -> dict:
        if self._call is None:
            raise PeerError("Peer calls require a running ACP identity")
        return await self._call(address, payload, timeout)

    @property
    def has_llm(self) -> bool:
        return bool(os.getenv("ASI1_API_KEY") or os.getenv("ASI_ONE_API_KEY")
                    or os.getenv("OPENROUTER_API_KEY"))

    async def complete(self, system: str, prompt: str) -> str:
        key = os.getenv("ASI1_API_KEY") or os.getenv("ASI_ONE_API_KEY")
        if key:
            base_url = os.getenv("ASI1_BASE_URL", "https://api.asi1.ai/v1")
            model = os.getenv("ASI1_MODEL", "asi1-mini")
        else:
            key = os.getenv("OPENROUTER_API_KEY")
            base_url = "https://openrouter.ai/api/v1"
            model = os.getenv("OPENROUTER_MODEL")
        if not key or not model:
            raise ValueError("ASI:One or an explicitly configured OpenRouter model is required")
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    f"{base_url.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json={"model": model, "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt},
                    ]},
                )
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
            raise ValueError("The configured language model could not complete the request") from exc
        if not isinstance(content, str) or not content.strip():
            raise ValueError("The language model returned an empty response")
        return content

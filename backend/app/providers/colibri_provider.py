"""Colibri provider: talks to a locally running `coli serve` through its OpenAI-compatible API
(github.com/JustVugg/colibri, Apache-2.0). It is the *preferred* chat backend; the router falls
back to Ollama automatically whenever Colibri is missing, slow to start, or failing.

Colibri is a separate program (large model weights, its own install). This module only needs the URL.
"""
import json
import time
from typing import Any, AsyncGenerator, Dict, List, Optional

import httpx
import structlog

from app.core.config import settings
from app.security.egress import is_local_url

logger = structlog.get_logger(__name__)

_HEALTH_TTL = 15.0  # seconds a positive health check is trusted


class ColibriError(RuntimeError):
    pass


class ColibriProvider:
    name = "colibri"

    def __init__(self):
        self._transport: Optional[httpx.AsyncBaseTransport] = None  # injectable for tests
        self._down_until = 0.0
        self._healthy_until = 0.0
        self._model: Optional[str] = None

    # ------------------------------------------------------------------ config
    @property
    def base_url(self) -> str:
        return settings.COLIBRI_BASE_URL.rstrip("/")

    @property
    def enabled(self) -> bool:
        return bool(settings.COLIBRI_ENABLED and settings.COLIBRI_BASE_URL)

    @property
    def is_local(self) -> bool:
        return is_local_url(self.base_url)

    def _headers(self) -> Dict[str, str]:
        h = {"Content-Type": "application/json"}
        if settings.COLIBRI_API_KEY:
            h["Authorization"] = f"Bearer {settings.COLIBRI_API_KEY}"
        return h

    def _client(self, read_timeout: Optional[float] = None) -> httpx.AsyncClient:
        t = httpx.Timeout(
            connect=settings.COLIBRI_CONNECT_TIMEOUT,
            read=read_timeout or settings.COLIBRI_READ_TIMEOUT,
            write=10.0, pool=5.0,
        )
        return httpx.AsyncClient(timeout=t, transport=self._transport)

    # ------------------------------------------------------------------ availability
    def mark_down(self, reason: str = "") -> None:
        self._healthy_until = 0.0
        self._down_until = time.monotonic() + settings.COLIBRI_COOLDOWN_SECONDS
        logger.warning("Colibri unavailable, using fallback", reason=reason[:200],
                       retry_in_s=settings.COLIBRI_COOLDOWN_SECONDS)

    def reset(self) -> None:
        self._down_until = 0.0
        self._healthy_until = 0.0
        self._model = None

    async def is_available(self) -> bool:
        if not self.enabled:
            return False
        now = time.monotonic()
        if now < self._down_until:
            return False
        if now < self._healthy_until:
            return True
        try:
            async with self._client(read_timeout=4.0) as client:
                res = await client.get(f"{self.base_url}/models", headers=self._headers())
            if res.status_code != 200:
                self.mark_down(f"/models returned HTTP {res.status_code}")
                return False
            try:
                data = res.json().get("data") or []
                if data and not self._model:
                    self._model = data[0].get("id")
            except Exception:
                pass
            self._healthy_until = now + _HEALTH_TTL
            return True
        except Exception as e:
            self.mark_down(f"{type(e).__name__}: {e}")
            return False

    async def check_health(self) -> Dict[str, Any]:
        if not self.enabled:
            return {"status": "disabled"}
        ok = await self.is_available()
        return {"status": "connected" if ok else "unreachable", "base_url": self.base_url,
                "model": self._model or settings.COLIBRI_MODEL or None, "local": self.is_local}

    # ------------------------------------------------------------------ chat
    def _payload(self, stream: bool, messages: List[Dict[str, str]]) -> Dict[str, Any]:
        return {
            "model": settings.COLIBRI_MODEL or self._model or "default",
            "messages": messages,
            "stream": stream,
            "temperature": 0.1,
            "top_p": 0.9,
            "enable_thinking": False,   # Colibri-specific switch; ignored by other OpenAI-style servers
        }

    @staticmethod
    def _raise_for_body(data: Dict[str, Any]) -> None:
        err = data.get("error")
        if err:
            raise ColibriError(err.get("message") if isinstance(err, dict) else str(err))

    async def generate_response(self, messages: List[Dict[str, str]]) -> str:
        async with self._client() as client:
            res = await client.post(f"{self.base_url}/chat/completions", headers=self._headers(),
                                    json=self._payload(False, messages))
        if res.status_code >= 400:
            raise ColibriError(f"HTTP {res.status_code}: {res.text[:200]}")
        data = res.json()
        self._raise_for_body(data)
        try:
            text = (data["choices"][0]["message"].get("content") or "").strip()
        except (KeyError, IndexError, TypeError):
            raise ColibriError("Malformed completion response")
        if not text:
            raise ColibriError("Empty completion")
        return text

    async def stream_response(self, messages: List[Dict[str, str]]) -> AsyncGenerator[str, None]:
        async with self._client() as client:
            async with client.stream("POST", f"{self.base_url}/chat/completions",
                                     headers=self._headers(), json=self._payload(True, messages)) as res:
                if res.status_code >= 400:
                    body = (await res.aread()).decode("utf-8", "ignore")[:200]
                    raise ColibriError(f"HTTP {res.status_code}: {body}")
                async for line in res.aiter_lines():
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        return
                    try:
                        data = json.loads(payload)
                    except ValueError:
                        continue
                    self._raise_for_body(data)
                    for choice in data.get("choices") or []:
                        content = (choice.get("delta") or {}).get("content")
                        if content:
                            yield content


colibri_provider = ColibriProvider()

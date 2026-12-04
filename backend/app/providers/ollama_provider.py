import json
import httpx
from typing import List, Dict, Any, Optional, AsyncGenerator
import structlog
from app.core.config import settings
from app.security.egress import assert_destination_allowed, is_local_url
from app.security.pii import pii_engine

logger = structlog.get_logger(__name__)


class OllamaProvider:
    """Provider for an Ollama instance (normally local). Models come from settings (auto-selected by RAM):
    - OLLAMA_EMBED_MODEL: text embeddings (default nomic-embed-text)
    - OLLAMA_CHAT_MODEL: answer generation (default qwen3:1.7b / qwen3:4b / qwen3:8b by hardware tier)
    Text only; no vision model is required.

    Ollama is the always-available fallback behind Colibri (see llm_router.py) and the only embedding
    backend. If it is pointed at a non-local host the egress guard applies.
    """

    name = "ollama"

    def __init__(self, base_url: str = settings.OLLAMA_BASE_URL):
        self.base_url = base_url.rstrip("/")
        self._transport: Optional[httpx.AsyncBaseTransport] = None  # injectable for tests

    def _client(self, timeout: float = 180.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, transport=self._transport)

    @property
    def is_local(self) -> bool:
        return is_local_url(self.base_url)

    # ------------------------------------------------------------------ embeddings
    async def get_embedding(self, text: str) -> List[float]:
        """Generates embedding for a single text using the configured embedding model."""
        embeddings = await self.get_embeddings_batch([text])
        return embeddings[0] if embeddings else []

    async def get_embeddings_batch(self, texts: List[str], batch_size: int = 16) -> List[List[float]]:
        """Generates embeddings for a batch of texts using Ollama embed endpoint in micro-batches."""
        if not texts:
            return []
        assert_destination_allowed(self.base_url, "Embedding endpoint")
        if not self.is_local and settings.PII_ENABLED:
            texts = [pii_engine.redact(t, mode="mask").text for t in texts]

        all_embeddings: List[List[float]] = []
        url = f"{self.base_url}/api/embed"

        async with self._client() as client:
            for i in range(0, len(texts), batch_size):
                sub_batch = texts[i:i + batch_size]
                payload = {"model": settings.OLLAMA_EMBED_MODEL, "input": sub_batch}
                try:
                    response = await client.post(url, json=payload)
                    if response.status_code == 200:
                        data = response.json()
                        all_embeddings.extend(data.get("embeddings", []))
                    else:
                        # Fallback to legacy endpoint if embed fails
                        for t in sub_batch:
                            legacy_res = await client.post(
                                f"{self.base_url}/api/embeddings",
                                json={"model": settings.OLLAMA_EMBED_MODEL, "prompt": t}
                            )
                            legacy_res.raise_for_status()
                            all_embeddings.append(legacy_res.json().get("embedding", []))
                except Exception as e:
                    logger.error("Failed to generate Ollama embeddings", offset=i, error=str(e), model=settings.OLLAMA_EMBED_MODEL)
                    raise RuntimeError(f"Ollama embedding error: {e}")

        return all_embeddings

    # ------------------------------------------------------------------ chat
    def _chat_payload(self, stream: bool, prompt, system_prompt, messages) -> Dict[str, Any]:
        chat_messages = []
        if system_prompt:
            chat_messages.append({"role": "system", "content": system_prompt})
        if messages:
            chat_messages.extend(messages)
        elif prompt:
            chat_messages.append({"role": "user", "content": prompt})
        return {
            "model": settings.OLLAMA_CHAT_MODEL,
            "messages": chat_messages,
            "think": False,  # skip qwen3 reasoning traces: much faster on CPU-only laptops
            "stream": stream,
            "options": {
                "temperature": 0.1,
                "top_p": 0.9,
                "num_ctx": settings.CONTEXT_WINDOW_SIZE,
                "repeat_penalty": 1.1
            }
        }

    async def generate_response(
        self,
        prompt: Optional[str] = None,
        system_prompt: Optional[str] = None,
        messages: Optional[List[Dict[str, str]]] = None
    ) -> str:
        """Generates the full answer text with the configured chat model."""
        payload = self._chat_payload(False, prompt, system_prompt, messages)
        async with self._client() as client:
            try:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
                data = response.json()
                if data.get("error"):
                    raise RuntimeError(data["error"])
                return data.get("message", {}).get("content", "").strip()
            except Exception as e:
                logger.error("Failed to generate response via Ollama", error=str(e))
                raise RuntimeError(f"Ollama generation error: {type(e).__name__}: {e}".rstrip(": "))

    async def stream_response(
        self,
        prompt: Optional[str] = None,
        system_prompt: Optional[str] = None,
        messages: Optional[List[Dict[str, str]]] = None
    ) -> AsyncGenerator[str, None]:
        """Streams tokens from the configured chat model with conversational memory."""
        payload = self._chat_payload(True, prompt, system_prompt, messages)
        async with self._client() as client:
            async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", "ignore")[:300]
                    raise RuntimeError(f"Ollama HTTP {response.status_code}: {body}")
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        chunk_data = json.loads(line)
                    except ValueError:
                        continue
                    if chunk_data.get("error"):
                        raise RuntimeError(f"Ollama error: {chunk_data['error']}")
                    content = chunk_data.get("message", {}).get("content", "")
                    if content:
                        yield content

    # ------------------------------------------------------------------ health
    async def check_health(self) -> Dict[str, Any]:
        """Checks connection to Ollama and available models."""
        async with self._client(timeout=5.0) as client:
            try:
                res = await client.get(f"{self.base_url}/api/tags")
                if res.status_code == 200:
                    models = [m.get("name") for m in res.json().get("models", [])]
                    return {
                        "status": "connected",
                        "available_models": models,
                        "required_models_present": {
                            "embed": any(settings.OLLAMA_EMBED_MODEL in m for m in models),
                            "chat": any(settings.OLLAMA_CHAT_MODEL in m for m in models),
                        }
                    }
            except Exception as e:
                return {"status": "unreachable", "error": str(e)}
        return {"status": "unknown"}


ollama_provider = OllamaProvider()

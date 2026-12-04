import json
import httpx
from typing import List, Dict, Any, Optional, AsyncGenerator
import structlog
from app.core.config import settings

logger = structlog.get_logger(__name__)


class OllamaProvider:
    """Provider for a local Ollama instance. Models come from settings (auto-selected by RAM):
    - OLLAMA_EMBED_MODEL: text embeddings (default nomic-embed-text)
    - OLLAMA_CHAT_MODEL: answer generation (default qwen3:1.7b / qwen3:4b / qwen3:8b by hardware tier)
    Text only; no vision model is required.
    """

    def __init__(self, base_url: str = settings.OLLAMA_BASE_URL):
        self.base_url = base_url.rstrip("/")

    async def get_embedding(self, text: str) -> List[float]:
        """Generates embedding for a single text using the configured embedding model."""
        embeddings = await self.get_embeddings_batch([text])
        return embeddings[0] if embeddings else []

    async def get_embeddings_batch(self, texts: List[str], batch_size: int = 16) -> List[List[float]]:
        """Generates embeddings for a batch of texts using Ollama embed endpoint in micro-batches."""
        if not texts:
            return []

        all_embeddings: List[List[float]] = []
        url = f"{self.base_url}/api/embed"
        
        async with httpx.AsyncClient(timeout=180.0) as client:
            for i in range(0, len(texts), batch_size):
                sub_batch = texts[i:i + batch_size]
                payload = {
                    "model": settings.OLLAMA_EMBED_MODEL,
                    "input": sub_batch
                }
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

    async def generate_response(
        self, 
        prompt: Optional[str] = None, 
        system_prompt: Optional[str] = None,
        messages: Optional[List[Dict[str, str]]] = None
    ) -> str:
        """Generates reasoning and synthesis text using the main SLM qwen3:4b with full chat history memory."""
        url = f"{self.base_url}/api/chat"
        
        chat_messages = []
        if system_prompt:
            chat_messages.append({"role": "system", "content": system_prompt})

        if messages:
            chat_messages.extend(messages)
        elif prompt:
            chat_messages.append({"role": "user", "content": prompt})

        payload = {
            "model": settings.OLLAMA_CHAT_MODEL,
            "messages": chat_messages,
            "think": False,  # skip qwen3 reasoning traces: much faster on CPU-only laptops
            "stream": False,
            "options": {
                "temperature": 0.1,
                "top_p": 0.9,
                "num_ctx": settings.CONTEXT_WINDOW_SIZE,
                "repeat_penalty": 1.1
            }
        }

        async with httpx.AsyncClient(timeout=180.0) as client:
            try:
                response = await client.post(url, json=payload)
                response.raise_for_status()
                data = response.json()
                return data.get("message", {}).get("content", "").strip()
            except Exception as e:
                logger.error("Failed to generate response via Qwen3 SLM", error=str(e))
                raise RuntimeError(f"Qwen3 SLM generation error: {e}")

    async def stream_response(
        self, 
        prompt: Optional[str] = None, 
        system_prompt: Optional[str] = None,
        messages: Optional[List[Dict[str, str]]] = None
    ) -> AsyncGenerator[str, None]:
        """Streams tokens from Qwen3:4b token by token with conversational memory."""
        url = f"{self.base_url}/api/chat"
        
        chat_messages = []
        if system_prompt:
            chat_messages.append({"role": "system", "content": system_prompt})

        if messages:
            chat_messages.extend(messages)
        elif prompt:
            chat_messages.append({"role": "user", "content": prompt})

        payload = {
            "model": settings.OLLAMA_CHAT_MODEL,
            "messages": chat_messages,
            "think": False,  # skip qwen3 reasoning traces: much faster on CPU-only laptops
            "stream": True,
            "options": {
                "temperature": 0.1,
                "top_p": 0.9,
                "num_ctx": settings.CONTEXT_WINDOW_SIZE,
                "repeat_penalty": 1.1
            }
        }

        async with httpx.AsyncClient(timeout=180.0) as client:
            async with client.stream("POST", url, json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        chunk_data = json.loads(line)
                        content = chunk_data.get("message", {}).get("content", "")
                        if content:
                            yield content
                    except Exception:
                        continue

    async def check_health(self) -> Dict[str, Any]:
        """Checks connection to Ollama and available models."""
        async with httpx.AsyncClient(timeout=5.0) as client:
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

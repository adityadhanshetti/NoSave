"""Test environment: isolated temp data dir + deterministic settings, set BEFORE the app is imported."""
import asyncio
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="nosave_tests_")
os.environ.update({
    "DATABASE_URL": f"sqlite+aiosqlite:///{_TMP.replace(os.sep, '/')}/test.db",
    "UPLOAD_DIR": os.path.join(_TMP, "uploads"),
    "TEMP_SESSIONS_DIR": os.path.join(_TMP, "temp"),
    "PROFILE": "light",
    "API_KEY": "",
    "TAVILY_API_KEY": "",
    "SEARXNG_URL": "",
    "COLIBRI_ENABLED": "true",
    "COLIBRI_BASE_URL": "http://127.0.0.1:8100/v1",
    "COLIBRI_COOLDOWN_SECONDS": "30",
    "ALLOW_REMOTE_LLM": "false",
    "PII_ENABLED": "true",
    "WEB_SEARCH_ENABLED": "true",
    "WEB_SEARCH_AUTO": "false",
    "WEB_FALLBACK_DUCKDUCKGO": "true",
    "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
    "OLLAMA_EMBED_MODEL": "nomic-embed-text",
    "OLLAMA_CHAT_MODEL": "qwen3:1.7b",
    "DEBUG": "false",
    "HOST": "127.0.0.1",
})

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _init_database():
    from app.core.database import init_db
    asyncio.run(init_db())
    yield


@pytest.fixture(autouse=True)
def _reset_providers():
    from app.providers.colibri_provider import colibri_provider
    from app.providers.ollama_provider import ollama_provider
    from app.services.web_search import web_search
    colibri_provider.reset()
    web_search._cache.clear()
    yield
    colibri_provider._transport = None
    ollama_provider._transport = None
    web_search._transport = None
    colibri_provider.reset()


# ---- deterministic fake embeddings: tests never depend on a running Ollama --------------------
import hashlib  # noqa: E402
import math  # noqa: E402
import re  # noqa: E402

_DIM = 128
_STOP = {"which", "is", "the", "in", "what", "and", "of", "a", "where", "does", "city", "work", "name", "role"}


def fake_embed(text: str):
    v = [0.0] * _DIM
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in _STOP:
            continue
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % _DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


@pytest.fixture(autouse=True)
def _fake_embeddings(monkeypatch):
    from app.providers.ollama_provider import ollama_provider

    async def batch(texts, batch_size=16):
        return [fake_embed(t) for t in texts]

    async def one(text):
        return fake_embed(text)

    monkeypatch.setattr(ollama_provider, "get_embeddings_batch", batch)
    monkeypatch.setattr(ollama_provider, "get_embedding", one)

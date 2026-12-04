import asyncio
import json

import httpx
import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.providers.ollama_provider import ollama_provider
from app.api import setup as setup_api


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture(autouse=True)
def _reset_job():
    setup_api._job.update(state="idle", current=None, percent=0, detail="", error=None)
    yield
    ollama_provider._transport = None


def fake_ollama(installed):
    pulled = []

    def handler(req: httpx.Request):
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n} for n in installed]})
        if req.url.path == "/api/pull":
            name = json.loads(req.content)["name"]
            pulled.append(name)
            lines = [{"status": "pulling manifest"}, {"status": "pulling", "total": 100, "completed": 50},
                     {"status": "pulling", "total": 100, "completed": 100}, {"status": "success"}]
            installed.append(name)
            return httpx.Response(200, text="\n".join(json.dumps(x) for x in lines))
        return httpx.Response(404)
    ollama_provider._transport = httpx.MockTransport(handler)
    return pulled


async def test_status_lists_missing_models_and_sizes(client):
    fake_ollama([])
    d = (await client.get("/api/setup/status")).json()
    assert d["ready"] is False and d["ollama"]["running"] is True
    assert len(d["models"]) == 2 and all(not m["installed"] for m in d["models"])
    assert d["download_gb"] > 0 and d["profile"]["name"] and d["hardware"]["cpu_threads"] >= 1


async def test_status_ready_when_everything_installed(client):
    from app.core.config import settings
    fake_ollama([settings.OLLAMA_EMBED_MODEL, settings.OLLAMA_CHAT_MODEL])
    assert (await client.get("/api/setup/status")).json()["ready"] is True


async def test_start_downloads_only_missing_models(client):
    from app.core.config import settings
    pulled = fake_ollama([settings.OLLAMA_EMBED_MODEL])
    r = await client.post("/api/setup/start")
    assert r.json()["started"] is True
    for _ in range(50):
        st = (await client.get("/api/setup/status")).json()
        if st["download"]["state"] != "running":
            break
        await asyncio.sleep(0.05)
    assert st["download"]["state"] == "done" and st["ready"] is True
    assert pulled == [settings.OLLAMA_CHAT_MODEL]


async def test_start_without_ollama_installed_explains(client, monkeypatch):
    def down(req):
        raise httpx.ConnectError("refused")
    ollama_provider._transport = httpx.MockTransport(down)
    monkeypatch.setattr(setup_api, "find_ollama", lambda: None)
    r = await client.post("/api/setup/start")
    assert r.status_code == 409 and "ollama.com" in r.json()["detail"]
    st = (await client.get("/api/setup/status")).json()
    assert st["ollama"]["installed"] is False and st["ready"] is False

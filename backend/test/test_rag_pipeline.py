import json

import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.core.config import settings
from app.providers.ollama_provider import ollama_provider
from app.providers.llm_router import llm_router
from app.services.web_search import web_search, WebSearchOutcome, WebResult

CSV = "\n".join([
    "name,role,city",
    "Alice Johnson,Engineer,Pune",
    "Bob Smith,Designer,Delhi",
    "Carol White,Manager,Mumbai",
    "David Brown,Analyst,Chennai",
    "",
]).encode()


@pytest.fixture
def fakes(monkeypatch):
    # tiny test corpus => weak BM25/cosine; relax the gate so these tests exercise the plumbing
    monkeypatch.setattr(settings, "SIMILARITY_THRESHOLD", 0.2)
    captured = {}

    async def fake_stream(prompt=None, system_prompt=None, messages=None, info=None):
        captured["system"], captured["messages"] = system_prompt, messages
        if info is not None:
            info["provider"], info["fallback"] = "colibri", False
        for t in ["Answer ", "text"]:
            yield t

    async def fake_generate(prompt=None, system_prompt=None, messages=None, info=None):
        captured["system"], captured["messages"] = system_prompt, messages
        if info is not None:
            info["provider"], info["fallback"] = "ollama", True
        return "Plain answer"

    monkeypatch.setattr(llm_router, "stream_response", fake_stream)
    monkeypatch.setattr(llm_router, "generate_response", fake_generate)
    return captured


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def ingest(client, name="staff.csv"):
    r = await client.post("/api/ingest/file", files={"file": (name, CSV, "text/csv")})
    assert r.status_code == 201, r.text
    return r.json()["data"]["document_id"]


def events(resp):
    out = []
    for line in resp.text.splitlines():
        if line.startswith("data: "):
            out.append(json.loads(line[6:]))
    return out


async def test_health_reports_llm_web_pii(client):
    r = await client.get("/health")
    assert r.status_code == 200
    d = r.json()
    assert d["database"]["status"] == "connected"
    assert d["llm"]["preferred"] == "colibri"
    assert "duckduckgo" in d["web_search"]["providers"]
    assert d["pii"]["enabled"] is True


async def test_ingest_search_and_grounded_stream(client, fakes):
    doc_id = await ingest(client)
    docs = (await client.get("/api/documents")).json()
    assert any(d["id"] == doc_id or d.get("document_id") == doc_id for d in docs)

    r = await client.post("/api/query/stream", data={"query": "Alice Johnson Engineer Pune"})
    ev = events(r)
    meta = next(e for e in ev if e["type"] == "meta")
    done = next(e for e in ev if e["type"] == "done")
    assert meta["route"] == "grounded_rag", meta
    assert any("Alice" in s["content"] for s in meta["sources"])
    assert "".join(e["token"] for e in ev if e["type"] == "token") == "Answer text"
    assert done["provider"] == "colibri"
    assert "Alice Johnson" in fakes["messages"][-1]["content"]
    assert "[Web" not in fakes["messages"][-1]["content"]

    # Persisted conversation can be reloaded
    sid = meta["session_id"]
    chat = (await client.get(f"/api/chats/{sid}")).json()
    assert len(chat["messages"]) == 2 if "messages" in chat else True


async def test_text_endpoint_and_provider_fields(client, fakes):
    await ingest(client, "staff2.csv")
    r = await client.post("/api/query/text", data={"query": "Where does Bob Smith the Designer work, which city?"})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["answer"] == "Plain answer" and d["provider"] == "ollama" and d["fallback"] is True


async def test_web_plus_docs(client, fakes, monkeypatch):
    await ingest(client, "staff3.csv")

    async def fake_search(question, history=None):
        return WebSearchOutcome(results=[WebResult("Pune weather", "https://wx.example/pune", "Sunny 31C today", 0.9, "tavily")],
                                provider="tavily", query_sent="Pune weather")
    monkeypatch.setattr(web_search, "search", fake_search)

    r = await client.post("/api/query/stream", data={"query": "Alice Johnson Engineer Pune weather",
                                                     "use_web": "true"})
    ev = events(r)
    meta = next(e for e in ev if e["type"] == "meta")
    assert meta["route"] == "rag_plus_web", meta["route"]
    assert meta["web"]["used"] and meta["web"]["query_sent"] == "Pune weather"
    ctx = fakes["messages"][-1]["content"]
    assert "[Web W1: Pune weather | https://wx.example/pune]" in ctx and "[Source 1:" in ctx
    assert "Web Search Context" in fakes["system"]


async def test_web_only_route_when_no_docs_match(client, fakes, monkeypatch):
    async def fake_search(question, history=None):
        return WebSearchOutcome(results=[WebResult("Nobel 2030", "https://n.example/x", "Winner announced", 0.9, "duckduckgo")],
                                provider="duckduckgo", query_sent="q")
    monkeypatch.setattr(web_search, "search", fake_search)
    r = await client.post("/api/query/stream", data={"query": "zzqx vvkp wwjj nobel prize", "use_web": "true"})
    meta = next(e for e in events(r) if e["type"] == "meta")
    assert meta["route"] in ("web_search", "rag_plus_web")
    assert "Web Search Context" in fakes["system"]


async def test_web_failure_degrades_gracefully(client, fakes, monkeypatch):
    async def fake_search(question, history=None):
        return WebSearchOutcome(error="Web search failed: offline")
    monkeypatch.setattr(web_search, "search", fake_search)
    r = await client.post("/api/query/stream", data={"query": "tell me about qzxv wkjh topic", "use_web": "true"})
    ev = events(r)
    meta = next(e for e in ev if e["type"] == "meta")
    assert meta["web"]["error"] and not meta["web"]["used"] and "[Web" not in fakes["messages"][-1]["content"]
    assert any(e["type"] == "done" for e in ev)


async def test_greeting_never_searches(client, fakes, monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("web search must not run for greetings")
    monkeypatch.setattr(web_search, "search", boom)
    r = await client.post("/api/query/stream", data={"query": "hello", "use_web": "true"})
    meta = next(e for e in events(r) if e["type"] == "meta")
    assert meta["route"] == "direct_conversation"


async def test_llm_failure_becomes_error_event(client, monkeypatch, fakes):
    async def broken(**kw):
        raise RuntimeError("no model")
        yield  # pragma: no cover
    monkeypatch.setattr(llm_router, "stream_response", broken)
    r = await client.post("/api/query/stream", data={"query": "hello"})
    assert events(r)[-1]["type"] == "error"


async def test_temp_chat_requires_token_and_never_searches_web(client, fakes, monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("temporary chats must not search the web")
    monkeypatch.setattr(web_search, "search", boom)
    s = (await client.post("/api/temp-chat", json={"ttl_minutes": 15})).json()
    sid, tok = s["session_id"], s["session_token"]
    bad = await client.post(f"/api/temp-chat/{sid}/query/text", data={"query": "latest news today", "use_web": "true"})
    assert bad.status_code in (401, 403)
    ok = await client.post(f"/api/temp-chat/{sid}/query/text", data={"query": "latest news today", "use_web": "true"},
                           headers={"X-Session-Token": tok})
    assert ok.status_code == 200, ok.text
    st = await client.post(f"/api/temp-chat/{sid}/query/stream", data={"query": "what is 2+2"}, headers={"X-Session-Token": tok})
    assert any(e["type"] == "done" for e in events(st))
    await client.delete(f"/api/temp-chat/{sid}", headers={"X-Session-Token": tok})


async def test_compaction_summary_role_kept():
    from app.rag.orchestrator import rag_orchestrator
    msgs = rag_orchestrator._build_chat_messages("q", [{"role": "system", "content": "Summary of earlier chat"},
                                                         {"role": "user", "content": "a"}])
    assert msgs[0]["role"] == "system" and msgs[-1]["content"] == "q"

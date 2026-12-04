import json
import httpx
import pytest
from app.core.config import settings
from app.providers.colibri_provider import colibri_provider
from app.providers.ollama_provider import ollama_provider
from app.providers.llm_router import llm_router, LLMError, LLMStreamInterrupted

MSGS = [{"role": "user", "content": "hello"}]


def sse(*tokens, done=True):
    body = "".join("data: " + json.dumps({"choices": [{"delta": {"content": t}}]}) + "\n\n" for t in tokens)
    return body + ("data: [DONE]\n\n" if done else "")


def ndjson(*tokens):
    return "".join(json.dumps({"message": {"content": t}, "done": False}) + "\n" for t in tokens) + \
        json.dumps({"message": {"content": ""}, "done": True}) + "\n"


class Calls:
    def __init__(self):
        self.colibri, self.ollama = [], []


def install(colibri_handler, ollama_handler):
    calls = Calls()

    def c(req):
        calls.colibri.append(req.url.path)
        return colibri_handler(req)

    def o(req):
        calls.ollama.append(req.url.path)
        return ollama_handler(req)

    colibri_provider._transport = httpx.MockTransport(c)
    ollama_provider._transport = httpx.MockTransport(o)
    return calls


def colibri_ok(req):
    if req.url.path.endswith("/models"):
        return httpx.Response(200, json={"data": [{"id": "coli-1"}]})
    body = json.loads(req.content)
    if body.get("stream"):
        return httpx.Response(200, text=sse("Hi ", "from ", "Colibri"))
    return httpx.Response(200, json={"choices": [{"message": {"content": "Colibri answer"}}]})


def ollama_ok(req):
    body = json.loads(req.content)
    if body.get("stream"):
        return httpx.Response(200, text=ndjson("Hi ", "from ", "Ollama"))
    return httpx.Response(200, json={"message": {"content": "Ollama answer"}})


async def collect(**kw):
    return "".join([t async for t in llm_router.stream_response(messages=MSGS, **kw)])


async def test_colibri_used_first():
    calls = install(colibri_ok, ollama_ok)
    info = {}
    assert await collect(info=info) == "Hi from Colibri"
    assert info["provider"] == "colibri" and not info["fallback"]
    assert calls.ollama == []
    assert await llm_router.generate_response(messages=MSGS) == "Colibri answer"


async def test_fallback_when_colibri_unreachable():
    def boom(req):
        raise httpx.ConnectError("refused")
    calls = install(boom, ollama_ok)
    info = {}
    assert await collect(info=info) == "Hi from Ollama"
    assert info["provider"] == "ollama" and info["fallback"] is True
    assert await llm_router.generate_response(messages=MSGS) == "Ollama answer"


async def test_fallback_on_http_500_and_cooldown():
    def broken(req):
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "x"}]})
        return httpx.Response(500, text="oom")
    calls = install(broken, ollama_ok)
    assert await collect() == "Hi from Ollama"
    n = len(calls.colibri)
    # Cooldown: Colibri is not contacted again
    assert await collect() == "Hi from Ollama"
    assert len(calls.colibri) == n


async def test_fallback_on_empty_answer():
    def empty(req):
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, text="data: [DONE]\n\n")
    install(empty, ollama_ok)
    assert await collect() == "Hi from Ollama"


async def test_fallback_on_error_payload_in_stream():
    def err(req):
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, text="data: " + json.dumps({"error": {"message": "model not loaded"}}) + "\n\n")
    install(err, ollama_ok)
    assert await collect() == "Hi from Ollama"


async def test_colibri_disabled(monkeypatch):
    monkeypatch.setattr(settings, "COLIBRI_ENABLED", False)
    calls = install(colibri_ok, ollama_ok)
    assert await collect() == "Hi from Ollama"
    assert calls.colibri == []


async def test_mid_stream_failure_is_reported_not_hidden():
    def cut(req):
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, text=sse("reasoning</think>partial", done=False) + "data: " + json.dumps({"error": "gpu lost"}) + "\n\n")
    calls = install(cut, ollama_ok)
    got = []
    with pytest.raises(LLMStreamInterrupted):
        async for t in llm_router.stream_response(messages=MSGS):
            got.append(t)
    assert got == ["partial"] and calls.ollama == []


async def test_failure_while_reasoning_is_hidden_so_it_falls_back():
    def cut(req):
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, text=sse("still thinking", done=False) + "data: " + json.dumps({"error": "gpu lost"}) + chr(10) * 2)
    install(cut, ollama_ok)
    assert await collect() == "Hi from Ollama"


async def test_reasoning_never_reaches_the_user():
    def reasoning(req):
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, text=sse("Let me analyze." + chr(10), done=False) + sse("</think>" + chr(10) + "Final answer"))
    install(reasoning, ollama_ok)
    assert (await collect()).strip() == "Final answer"


async def test_both_fail():
    def boom(req):
        raise httpx.ConnectError("refused")
    install(boom, boom)
    with pytest.raises(LLMError):
        await collect()
    with pytest.raises(LLMError):
        await llm_router.generate_response(messages=MSGS)


async def test_ollama_error_line_raises():
    def err(req):
        return httpx.Response(200, text=json.dumps({"error": "model not found"}) + "\n")
    install(lambda r: (_ for _ in ()).throw(httpx.ConnectError("x")), err)
    with pytest.raises(LLMError):
        await collect()


async def test_remote_colibri_refused_by_default(monkeypatch):
    monkeypatch.setattr(settings, "COLIBRI_BASE_URL", "https://remote.example.com/v1")
    calls = install(colibri_ok, ollama_ok)
    assert await collect() == "Hi from Ollama"


async def test_remote_colibri_redacts_and_restores(monkeypatch):
    monkeypatch.setattr(settings, "COLIBRI_BASE_URL", "https://remote.example.com/v1")
    monkeypatch.setattr(settings, "ALLOW_REMOTE_LLM", True)
    seen = {}

    def remote(req):
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        seen["body"] = req.content.decode()
        return httpx.Response(200, text=sse("Write to ", "<EMAI", "L_1> today"))
    install(remote, ollama_ok)
    text = "".join([t async for t in llm_router.stream_response(
        messages=[{"role": "user", "content": "mail me at secret.person@example.com"}])])
    assert "secret.person@example.com" not in seen["body"]
    assert text == "Write to secret.person@example.com today"

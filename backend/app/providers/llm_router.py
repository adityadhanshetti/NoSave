"""LLM router: Colibri first, Ollama as the automatic fallback.

* Colibri is tried first when enabled and healthy (cheap cached health check).
* Any failure before the first token (down, HTTP error, timeout, malformed reply) transparently
  falls back to Ollama, and Colibri is skipped for COLIBRI_COOLDOWN_SECONDS.
* A failure *after* tokens were already streamed cannot be hidden (the user has seen a partial answer):
  it raises LLMStreamInterrupted instead of silently restarting.
* Any provider that is not on this machine is refused unless ALLOW_REMOTE_LLM=true, and then the
  whole prompt is PII-redacted (placeholders are restored in the reply).
"""
from typing import Any, AsyncGenerator, Dict, List, Optional

import structlog

from app.core.config import settings

from app.providers.colibri_provider import colibri_provider
from app.providers.ollama_provider import ollama_provider
from app.providers.reasoning import ReasoningFilter, clean_reasoning
from app.security.egress import EgressBlocked, assert_destination_allowed, redact_messages
from app.security.pii import StreamRestorer, restore

logger = structlog.get_logger(__name__)


def _why(e: BaseException) -> str:
    """Readable reason: some errors (e.g. httpx timeouts) have an empty message."""
    return f"{type(e).__name__}: {e}".rstrip(": ")


class LLMError(RuntimeError):
    """No provider could produce an answer."""


class LLMStreamInterrupted(LLMError):
    """The provider failed after part of the answer had already been delivered."""


def _build_messages(prompt: Optional[str], system_prompt: Optional[str],
                    messages: Optional[List[Dict[str, str]]]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    if system_prompt:
        out.append({"role": "system", "content": system_prompt})
    if messages:
        out.extend(messages)
    elif prompt:
        out.append({"role": "user", "content": prompt})
    return out


class LLMRouter:
    def __init__(self, colibri=colibri_provider, ollama=ollama_provider):
        self.colibri = colibri
        self.ollama = ollama

    # ------------------------------------------------------------------ helpers
    async def _chain(self) -> List[Any]:
        chain = []
        if await self.colibri.is_available():
            chain.append(self.colibri)
        chain.append(self.ollama)
        return chain

    @staticmethod
    def _prepare(provider, system_prompt, messages):
        """Applies the egress policy for this provider. Returns (messages, mapping)."""
        assert_destination_allowed(provider.base_url, f"{provider.name} endpoint")
        msgs = list(messages)
        mapping: Dict[str, str] = {}
        if not provider.is_local:
            # system prompt is already inside `messages` (role=system); redact the whole list
            msgs, _, mapping = redact_messages(msgs, None)
        return msgs, mapping

    async def status(self) -> Dict[str, Any]:
        return {
            "preferred": "colibri" if self.colibri.enabled else "ollama",
            "colibri": await self.colibri.check_health(),
            "ollama": await self.ollama.check_health(),
        }

    # ------------------------------------------------------------------ non-streaming
    async def generate_response(self, prompt: Optional[str] = None, system_prompt: Optional[str] = None,
                                messages: Optional[List[Dict[str, str]]] = None,
                                info: Optional[Dict[str, Any]] = None) -> str:
        full = _build_messages(prompt, system_prompt, messages)
        errors: List[str] = []
        for provider in await self._chain():
            try:
                msgs, mapping = self._prepare(provider, None, full)
                if provider is self.colibri:
                    text = await provider.generate_response(msgs)
                else:
                    text = await provider.generate_response(messages=msgs)
                if not (text or "").strip():
                    raise LLMError(f"{provider.name} returned an empty answer")
                if info is not None:
                    info["provider"] = provider.name
                    info["fallback"] = provider is not self.colibri and self.colibri.enabled
                return clean_reasoning(restore(text, mapping))
            except EgressBlocked as e:
                errors.append(f"{provider.name}: {_why(e)}")
            except Exception as e:
                errors.append(f"{provider.name}: {_why(e)}")
                if provider is self.colibri:
                    self.colibri.mark_down(_why(e))
        raise LLMError("No language model available. " + " | ".join(errors))

    # ------------------------------------------------------------------ streaming
    async def stream_response(self, prompt: Optional[str] = None, system_prompt: Optional[str] = None,
                              messages: Optional[List[Dict[str, str]]] = None,
                              info: Optional[Dict[str, Any]] = None) -> AsyncGenerator[str, None]:
        full = _build_messages(prompt, system_prompt, messages)
        errors: List[str] = []
        for provider in await self._chain():
            started = False   # True once visible text has been sent to the user
            try:
                msgs, mapping = self._prepare(provider, None, full)
                restorer = StreamRestorer(mapping)
                # Colibri's Flint cannot switch reasoning off: hold its output until the reasoning ends
                think = ReasoningFilter(expect_reasoning=provider is self.colibri,
                                        hold_limit=settings.REASONING_HOLD_CHARS)
                source = (provider.stream_response(msgs) if provider is self.colibri
                          else provider.stream_response(messages=msgs))
                got_any = False
                async for token in source:
                    if not got_any:
                        got_any = True
                        if info is not None:
                            info["provider"] = provider.name
                            info["fallback"] = provider is not self.colibri and self.colibri.enabled
                    out = think.feed(restorer.feed(token))
                    if out:
                        started = True
                        yield out
                tail = think.feed(restorer.flush()) + think.flush()
                if tail:
                    started = True
                    yield tail
                if not started:
                    # An empty answer is treated as a failure so the next provider gets a chance
                    raise LLMError(f"{provider.name} returned an empty answer")
                return
            except EgressBlocked as e:
                errors.append(f"{provider.name}: {_why(e)}")
            except Exception as e:
                if started:
                    if provider is self.colibri:
                        self.colibri.mark_down(_why(e))
                    raise LLMStreamInterrupted(f"{provider.name} stopped mid-answer: {_why(e)}") from e
                errors.append(f"{provider.name}: {_why(e)}")
                if provider is self.colibri:
                    self.colibri.mark_down(_why(e))
        raise LLMError("No language model available. " + " | ".join(errors))


llm_router = LLMRouter()

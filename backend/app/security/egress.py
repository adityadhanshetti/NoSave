"""Egress guard: decides whether a destination is on this machine and scrubs PII from anything
that is not. Every outbound network feature (web search, remote LLM endpoints) goes through here."""
import ipaddress
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import structlog

from app.core.config import settings
from app.security.pii import Redaction, pii_engine

logger = structlog.get_logger(__name__)

_LOCAL_NAMES = {"localhost", "localhost.localdomain", "host.docker.internal"}


class EgressBlocked(Exception):
    """Raised when data must not leave the machine."""


def is_local_url(url: str) -> bool:
    """True when the URL points at this machine (loopback). Private LAN addresses are NOT local:
    they are other computers."""
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False
    if host in _LOCAL_NAMES or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def assert_destination_allowed(url: str, what: str = "LLM endpoint") -> None:
    """Refuse non-local model endpoints unless the user explicitly opted in."""
    if is_local_url(url):
        return
    if not settings.ALLOW_REMOTE_LLM:
        raise EgressBlocked(
            f"{what} {urlparse(url).hostname!r} is not on this machine. "
            "Set ALLOW_REMOTE_LLM=true to permit it (prompts will be PII-redacted)."
        )


def redact_messages(messages: List[Dict[str, str]], system_prompt: Optional[str]
                    ) -> Tuple[List[Dict[str, str]], Optional[str], Dict[str, str]]:
    """Redacts every string of a chat request with ONE shared placeholder map."""
    mapping: Dict[str, str] = {}
    if not settings.PII_ENABLED:
        return messages, system_prompt, mapping
    out = []
    for m in messages:
        r = pii_engine.redact(m.get("content", ""), mode="placeholder", mapping=mapping)
        out.append({**m, "content": r.text})
    sp = pii_engine.redact(system_prompt, mode="placeholder", mapping=mapping).text if system_prompt else system_prompt
    return out, sp, mapping


def sanitize_search_query(query: str) -> Redaction:
    """Web-search queries: PII spans are *removed* (placeholders are just noise for a search engine)."""
    if not settings.PII_ENABLED:
        return Redaction(text=query)
    return pii_engine.redact(query, mode="remove")

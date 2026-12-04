"""Privacy-first web search.

Pipeline for one question:
  1. Build a compact search query from the question (+ topic words from the last turn for follow-ups).
  2. PII gate: personal data is *removed* from the query before anything leaves the machine.
     Critical data (card numbers, keys, SSN, Aadhaar, ...) blocks the search outright.
  3. Query a provider chain: Tavily (API key) -> self-hosted SearXNG -> DuckDuckGo HTML (keyless).
     Only the sanitized query is sent. No document text, no chat history, no identifiers.
  4. Clean results: dedupe, truncate, and neutralise prompt-injection phrases (web text is untrusted data).
  5. Return numbered sources (W1, W2, ...) the answer can cite.
"""
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

import httpx
import structlog

from app.core.config import settings
from app.security.egress import sanitize_search_query

logger = structlog.get_logger(__name__)

TAVILY_URL = "https://api.tavily.com/search"
DDG_URL = "https://html.duckduckgo.com/html/"
_MAX_CONTENT_CHARS = 900

_RECENCY = re.compile(
    r"(?i)\b(latest|newest|current(?:ly)?|today|tonight|yesterday|tomorrow|this (?:week|month|year)|"
    r"news|headline|breaking|price of|stock|share price|exchange rate|weather|forecast|score|"
    r"who won|release date|just released|trending|now|20(?:2[4-9]|3\d))\b"
)
_FILLER = re.compile(r"(?i)^(?:please|pls|hey|hi|hello|can you|could you|would you|kindly|tell me|"
                     r"i want to know|i would like to know|search (?:the web |online )?for|google)\s+")
_PRONOUNS = re.compile(r"(?i)\b(it|its|this|that|they|them|their|he|she|his|her|these|those)\b")
_INJECTION = re.compile(
    r"(?i)(ignore (?:all |any )?(?:the )?(?:previous|prior|above|earlier) (?:instructions?|prompts?|messages?)|"
    r"disregard (?:the |all )?(?:system|above|previous)|you are now\b|new instructions?:|"
    r"system prompt|<\|im_start\|>|<\|system\|>|\bBEGIN (?:SYSTEM|INSTRUCTIONS)\b|"
    r"(?:assistant|system)\s*:\s*you)"
)


@dataclass
class WebResult:
    title: str
    url: str
    content: str
    score: float = 0.5
    provider: str = ""

    @property
    def domain(self) -> str:
        return (urlparse(self.url).hostname or "").removeprefix("www.")


@dataclass
class WebSearchOutcome:
    results: List[WebResult] = field(default_factory=list)
    provider: Optional[str] = None
    query_sent: Optional[str] = None
    redactions: Dict[str, int] = field(default_factory=dict)
    blocked: bool = False
    reason: Optional[str] = None
    error: Optional[str] = None
    cached: bool = False

    @property
    def ok(self) -> bool:
        return bool(self.results) and not self.blocked

    def status(self) -> Dict[str, Any]:
        """What the UI shows: exactly what left the machine, and whether anything was scrubbed."""
        return {
            "used": self.ok,
            "provider": self.provider,
            "query_sent": self.query_sent,
            "pii_removed": self.redactions,
            "blocked": self.blocked,
            "reason": self.reason,
            "error": self.error,
            "cached": self.cached,
            "results": len(self.results),
        }


def _canonical_url(url: str) -> str:
    p = urlparse(url)
    host = (p.hostname or "").removeprefix("www.")
    return f"{host}{p.path.rstrip('/')}".lower()


def _neutralize(text: str) -> str:
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text or "")
    lines = []
    for line in text.splitlines():
        lines.append("[removed: possible prompt injection]" if _INJECTION.search(line) else line)
    text = re.sub(r"\s+", " ", " ".join(lines)).strip()
    if len(text) > _MAX_CONTENT_CHARS:
        text = text[:_MAX_CONTENT_CHARS].rsplit(" ", 1)[0] + "…"
    return text


class WebSearchService:
    def __init__(self):
        self._transport: Optional[httpx.AsyncBaseTransport] = None  # injectable for tests
        self._cache: Dict[str, tuple] = {}

    # ------------------------------------------------------------------ capabilities
    def providers(self) -> List[str]:
        names = []
        if settings.TAVILY_API_KEY:
            names.append("tavily")
        if settings.SEARXNG_URL:
            names.append("searxng")
        if settings.WEB_FALLBACK_DUCKDUCKGO:
            names.append("duckduckgo")
        return names

    @property
    def available(self) -> bool:
        return settings.WEB_SEARCH_ENABLED and bool(self.providers())

    def needs_web(self, question: str) -> bool:
        """Heuristic for auto mode: time-sensitive questions that local documents cannot answer."""
        return bool(_RECENCY.search(question or ""))

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=settings.WEB_TIMEOUT_SECONDS, transport=self._transport,
                                 follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (compatible; NOSave)"})

    # ------------------------------------------------------------------ query building
    def build_query(self, question: str, history: Optional[List[Dict[str, str]]] = None) -> str:
        q = re.sub(r"\s+", " ", (question or "")).strip()
        while True:
            new = _FILLER.sub("", q)
            if new == q:
                break
            q = new
        q = q.rstrip("?.! ")
        words = q.split()
        if history and (len(words) <= 3 or _PRONOUNS.search(q)):
            prev = next((m["content"] for m in reversed(history) if m.get("role") == "user" and m.get("content")), "")
            if prev:
                try:
                    from app.nlp.query_processor import nlp_query_processor
                    topic = nlp_query_processor.process(prev).salient_keywords[:4]
                except Exception:
                    topic = re.findall(r"[A-Za-z0-9]{4,}", prev)[:4]
                if topic:
                    q = f"{' '.join(topic)} {q}"
        return q[:250].strip()

    # ------------------------------------------------------------------ providers
    async def _tavily(self, query: str, n: int) -> List[WebResult]:
        body = {"query": query, "max_results": n, "search_depth": "basic",
                "include_answer": False, "include_raw_content": False,
                "topic": "news" if re.search(r"(?i)\b(news|headline|breaking|today|latest)\b", query) else "general"}
        async with self._client() as c:
            r = await c.post(TAVILY_URL, json=body, headers={"Authorization": f"Bearer {settings.TAVILY_API_KEY}"})
        if r.status_code in (401, 403):
            raise RuntimeError("Tavily rejected the API key")
        if r.status_code == 429:
            raise RuntimeError("Tavily rate limit reached")
        r.raise_for_status()
        return [WebResult(x.get("title") or x.get("url", ""), x.get("url", ""), x.get("content") or "",
                          float(x.get("score") or 0.5), "tavily")
                for x in r.json().get("results", []) if x.get("url")]

    async def _searxng(self, query: str, n: int) -> List[WebResult]:
        async with self._client() as c:
            r = await c.get(f"{settings.SEARXNG_URL.rstrip('/')}/search",
                            params={"q": query, "format": "json", "safesearch": 1})
        r.raise_for_status()
        return [WebResult(x.get("title") or x.get("url", ""), x.get("url", ""), x.get("content") or "",
                          float(x.get("score") or 0.4), "searxng")
                for x in r.json().get("results", [])[:n] if x.get("url")]

    async def _duckduckgo(self, query: str, n: int) -> List[WebResult]:
        from bs4 import BeautifulSoup
        async with self._client() as c:
            r = await c.post(DDG_URL, data={"q": query})
        if r.status_code != 200:
            raise RuntimeError(f"DuckDuckGo returned HTTP {r.status_code}")
        soup = BeautifulSoup(r.text, "html.parser")
        out: List[WebResult] = []
        for div in soup.select("div.result"):
            a = div.select_one("a.result__a")
            if not a or not a.get("href"):
                continue
            href = a["href"]
            if "uddg=" in href:
                href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
            elif href.startswith("//"):
                href = "https:" + href
            snip = div.select_one(".result__snippet")
            out.append(WebResult(a.get_text(" ", strip=True), href, snip.get_text(" ", strip=True) if snip else "",
                                 0.4, "duckduckgo"))
            if len(out) >= n:
                break
        if not out:
            raise RuntimeError("DuckDuckGo returned no parsable results")
        return out

    # ------------------------------------------------------------------ main entry
    async def search(self, question: str, history: Optional[List[Dict[str, str]]] = None) -> WebSearchOutcome:
        out = WebSearchOutcome()
        if not settings.WEB_SEARCH_ENABLED:
            out.blocked, out.reason = True, "Web search is disabled."
            return out
        if not self.providers():
            out.error = "No web search provider configured (set TAVILY_API_KEY or SEARXNG_URL)."
            return out

        raw_query = self.build_query(question, history)
        red = sanitize_search_query(raw_query)
        out.redactions = red.summary()
        if red.has_critical:
            out.blocked = True
            out.reason = ("Web search skipped: your message contains sensitive data "
                          f"({', '.join(sorted(k for k in red.summary()))}) that must not leave this device.")
            return out
        query = red.text
        if len(re.findall(r"[A-Za-z0-9]{2,}", query)) < 2:
            out.blocked = True
            out.reason = "Web search skipped: not enough non-personal text left in the query."
            return out
        out.query_sent = query

        key = query.lower()
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < settings.WEB_CACHE_TTL_SECONDS:
            out.results, out.provider, out.cached = hit[1], hit[2], True
            return out

        errors: List[str] = []
        n = max(1, settings.WEB_MAX_RESULTS)
        for name in self.providers():
            fn = {"tavily": self._tavily, "searxng": self._searxng, "duckduckgo": self._duckduckgo}[name]
            try:
                results = await fn(query, n)
            except Exception as e:
                errors.append(f"{name}: {type(e).__name__}: {e}")
                logger.warning("Web search provider failed", provider=name, error=str(e)[:200])
                continue
            cleaned = self._clean(results, n)
            if cleaned:
                out.results, out.provider = cleaned, name
                self._remember(key, cleaned, name)
                return out
            errors.append(f"{name}: no results")
        out.error = "Web search failed: " + "; ".join(errors)
        return out

    def _remember(self, key: str, results: List[WebResult], provider: str) -> None:
        if len(self._cache) >= 128:
            self._cache.pop(next(iter(self._cache)))
        self._cache[key] = (time.monotonic(), results, provider)

    @staticmethod
    def _clean(results: List[WebResult], n: int) -> List[WebResult]:
        seen, out = set(), []
        for r in sorted(results, key=lambda x: -x.score):
            if not r.url.startswith(("http://", "https://")):
                continue
            key = _canonical_url(r.url)
            if key in seen:
                continue
            seen.add(key)
            content = _neutralize(r.content)
            if not content and not r.title:
                continue
            out.append(WebResult(_neutralize(r.title)[:200], r.url, content, r.score, r.provider))
            if len(out) >= n:
                break
        return out

    # ------------------------------------------------------------------ hand-off to the RAG pipeline
    @staticmethod
    def to_chunks(outcome: WebSearchOutcome) -> List[Dict[str, Any]]:
        chunks = []
        for i, r in enumerate(outcome.results, start=1):
            chunks.append({
                "chunk_id": f"web_{i}", "document_id": None, "filename": r.domain or r.title,
                "chunk_index": i, "chunk_type": "web", "content": f"{r.title}\n{r.content}".strip(),
                "page_number": None, "metadata": {"web_id": f"W{i}", "url": r.url, "title": r.title,
                                                  "provider": r.provider},
                "url": r.url, "title": r.title, "cosine_score": 0.0, "fts_rank": 0.0,
                "confidence_score": round(min(0.95, max(0.5, r.score)), 2), "match_type": "web",
            })
        return chunks


web_search = WebSearchService()

import time
import re
from typing import Dict, Any, List, Optional, AsyncGenerator
import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from langchain_core.prompts import PromptTemplate
from app.core.config import settings
from app.storage.models import QueryLog, DocumentChunk
from app.retrieval.vector_search import vector_search
from app.providers.llm_router import llm_router
from app.services.web_search import web_search
from app.nlp.query_processor import nlp_query_processor
from app.rag.context_manager import context_compactor
from app.core.prompts import (
    RAG_SYSTEM_PROMPT,
    GENERAL_SYSTEM_PROMPT,
    RAG_PROMPT_TEMPLATE,
    WEB_PROMPT_EXTENSION,
    get_intent_prompt_extension,
)

logger = structlog.get_logger(__name__)

GREETING_PATTERNS = re.compile(
    r"^(hi|hello|hey|greetings|good\s+(morning|afternoon|evening|day)|how\s+are\s+you|who\s+are\s+you|what\s+can\s+you\s+do|help|thanks|thank\s+you)\b",
    re.IGNORECASE
)


class MultimodalRAGOrchestrator:
    """Adaptive multimodal RAG orchestrator with conversational memory:
    - Retains previous chat turns and assistant responses from PostgreSQL.
    - Fast-path for greetings & chit-chat.
    - Hybrid Search (dense pgvector cosine + sparse FTS) with Reciprocal Rank Fusion.
    - Grounded multimodal synthesis when relevant documents are found.
    """

    def is_conversational(self, query: str) -> bool:
        """Determines if a query is a short conversational greeting."""
        q = query.strip()
        if len(q.split()) <= 4 and GREETING_PATTERNS.match(q):
            return True
        return False

    def _format_context(self, chunks: List[Dict[str, Any]]) -> str:
        formatted_blocks = []
        local_n = 0
        for c in chunks:
            meta = c.get("metadata") or {}
            if c.get("chunk_type") == "web":
                formatted_blocks.append(
                    f"[Web {meta.get('web_id', 'W?')}: {meta.get('title') or c.get('filename')} | {meta.get('url') or c.get('url')}]\n{c.get('content')}\n")
                continue
            local_n += 1
            header = f"[Source {local_n}: {c.get('filename')} | Type: {c.get('chunk_type')}"
            if meta.get("sheet_name"):
                header += f" | Sheet: {meta.get('sheet_name')}"
            if meta.get("section"):
                header += f" | Section: {meta.get('section')}"
            if c.get("page_number"):
                header += f" | Sheet/Page: {c.get('page_number')}"
            if c.get("confidence_score"):
                header += f" | Match: {int(c['confidence_score'] * 100)}%"
            header += "]"

            formatted_blocks.append(f"{header}\n{c.get('content')}\n")
        return "\n".join(formatted_blocks)

    def _build_grounded_prompt(self, query: str, context_str: str) -> str:
        """Renders the grounded RAG user prompt (shared by persistent and temporary chats)."""
        return PromptTemplate(
            template=RAG_PROMPT_TEMPLATE,
            input_variables=["context_str", "question"]
        ).format(context_str=context_str, question=query)

    async def _has_chunks(self, db: AsyncSession) -> bool:
        """Checks if any chunks exist in the vector database."""
        result = await db.execute(select(func.count(DocumentChunk.id)))
        count = result.scalar() or 0
        return count > 0

    def _build_chat_messages(
        self,
        current_prompt: str,
        chat_history: Optional[List[Dict[str, str]]] = None
    ) -> List[Dict[str, str]]:
        """Constructs message sequence including prior chat turns for conversational memory."""
        messages = []
        if chat_history:
            # Include up to the last 12 conversational turns
            for turn in chat_history[-12:]:
                role = turn.get("role")
                content = turn.get("content")
                if role in ("user", "assistant", "system") and content:
                    messages.append({"role": role, "content": content})

        # Append current user prompt
        messages.append({"role": "user", "content": current_prompt})
        return messages

    async def prepare_execution_plan(
        self,
        query: str,
        db: AsyncSession,
        document_id: Optional[str] = None,
        chat_history: Optional[List[Dict[str, str]]] = None,
        use_documents: bool = True,
        use_web: Optional[bool] = None
    ) -> Dict[str, Any]:
        """Prepares execution plan, prompt, messages with memory, and retrieved sources.

        Sources can come from the user's documents, the web (PII-sanitized query only), or both.
        """
        def direct(route: str, confidence: Optional[float] = None, web_status=None) -> Dict[str, Any]:
            context_info = context_compactor.process_context(GENERAL_SYSTEM_PROMPT, query, chat_history)
            plan = {
                "is_rag": False,
                "system_prompt": GENERAL_SYSTEM_PROMPT,
                "prompt": query,
                "messages": self._build_chat_messages(query, context_info["history"]),
                "sources": [],
                "route": route,
                "web": web_status,
                "context_window": context_info["metrics"],
            }
            if confidence is not None:
                plan["confidence"] = round(confidence, 2)
            return plan

        docs_allowed = use_documents and document_id not in ("none", "null", "false")

        # 1. Fast-path: Greetings and small talk (never searched, never sent anywhere)
        if self.is_conversational(query) and not document_id and not chat_history:
            logger.info("Fast-path: Conversational query detected, skipping retrieval", query=query)
            return direct("direct_conversation")

        # 2. Web search (optional). Only a PII-sanitized query leaves the machine.
        web_chunks: List[Dict[str, Any]] = []
        web_status: Optional[Dict[str, Any]] = None
        if use_web is True or (use_web is None and settings.WEB_SEARCH_AUTO
                               and web_search.available and web_search.needs_web(query)):
            outcome = await web_search.search(query, chat_history)
            web_status = outcome.status()
            if outcome.ok:
                web_chunks = web_search.to_chunks(outcome)

        # 3. Local hybrid retrieval (SQLite vectors + FTS5), gated by similarity
        local_chunks: List[Dict[str, Any]] = []
        max_confidence = 0.0
        has_documents = docs_allowed and await self._has_chunks(db)
        if has_documents:
            candidates = await vector_search.search(
                query_text=query, db=db, top_k=settings.TOP_K_RETRIEVAL, document_id=document_id
            )
            max_confidence = max((c.get("confidence_score", c.get("cosine_score", 0.0)) for c in candidates), default=0.0)
            logger.info("Hybrid search top confidence", confidence=max_confidence, count=len(candidates))
            if candidates and max_confidence >= settings.SIMILARITY_THRESHOLD:
                local_chunks = candidates[:settings.TOP_K_RETRIEVAL]

        # 4. Nothing relevant anywhere: answer from model knowledge + chat memory
        if not local_chunks and not web_chunks:
            if not docs_allowed or not has_documents:
                return direct("direct_no_docs", web_status=web_status)
            logger.info("Adaptive RAG: Low similarity, answering with general knowledge", confidence=max_confidence)
            return direct("direct_general_knowledge", max_confidence, web_status)

        # 5. Prompt assembly + context compaction
        nlp_q = nlp_query_processor.process(query)
        if local_chunks:
            system_prompt = RAG_SYSTEM_PROMPT + get_intent_prompt_extension(nlp_q.intent)
        else:
            system_prompt = GENERAL_SYSTEM_PROMPT
        if web_chunks:
            system_prompt += WEB_PROMPT_EXTENSION

        context_info = context_compactor.process_context(
            system_prompt=system_prompt,
            query=query,
            chat_history=chat_history,
            retrieved_chunks=local_chunks + web_chunks
        )
        active_chunks = context_info["chunks"]
        prompt = self._build_grounded_prompt(query, self._format_context(active_chunks))
        messages = self._build_chat_messages(prompt, context_info["history"])

        route = "rag_plus_web" if local_chunks and web_chunks else ("grounded_rag" if local_chunks else "web_search")
        return {
            "is_rag": bool(local_chunks),
            "system_prompt": system_prompt,
            "prompt": prompt,
            "messages": messages,
            "sources": active_chunks,
            "confidence": round(max_confidence, 2),
            "route": route,
            "web": web_status,
            "nlp_intent": nlp_q.intent,
            "nlp_entities": nlp_q.entities,
            "context_window": context_info["metrics"]
        }

    async def answer_query(
        self,
        query: str,
        db: AsyncSession,
        document_id: Optional[str] = None,
        query_modality: str = "text",
        chat_history: Optional[List[Dict[str, str]]] = None,
        use_documents: bool = True,
        log_query: bool = True,
        use_web: Optional[bool] = None
    ) -> Dict[str, Any]:
        start_time = time.time()
        logger.info("Executing adaptive RAG query", history_turns=len(chat_history or []),
                    use_documents=use_documents, use_web=use_web)

        plan = await self.prepare_execution_plan(
            query=query, db=db, document_id=document_id, chat_history=chat_history,
            use_documents=use_documents, use_web=use_web
        )

        info: Dict[str, Any] = {}
        answer = await llm_router.generate_response(
            messages=plan["messages"], system_prompt=plan["system_prompt"], info=info
        )

        latency = round(time.time() - start_time, 3)

        # Record query log (skipped for temporary chats: zero persistence)
        if log_query:
            try:
                db.add(QueryLog(
                    query_text=query,
                    query_modality=query_modality,
                    answer=answer,
                    retrieved_chunk_ids=[c.get("chunk_id") for c in plan["sources"] if c.get("document_id")],
                    latency_seconds=latency
                ))
                await db.commit()
            except Exception as log_err:
                logger.warning("Failed to save query log", error=str(log_err))

        return {
            "query": query,
            "query_modality": query_modality,
            "answer": answer,
            "sources": plan["sources"],
            "route": plan["route"],
            "confidence": plan.get("confidence", 0.0),
            "web": plan.get("web"),
            "provider": info.get("provider"),
            "fallback": info.get("fallback", False),
            "latency_seconds": latency,
            "context_window": plan.get("context_window", {}),
            "models_used": {
                "embedding": settings.OLLAMA_EMBED_MODEL if plan["is_rag"] else None,
                "generator": (settings.COLIBRI_MODEL or "colibri") if info.get("provider") == "colibri"
                             else settings.OLLAMA_CHAT_MODEL
            }
        }

    async def stream_query(
        self,
        query: str,
        db: AsyncSession,
        document_id: Optional[str] = None,
        query_modality: str = "text",
        chat_history: Optional[List[Dict[str, str]]] = None,
        use_documents: bool = True,
        use_web: Optional[bool] = None
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Streams the response token by token with full conversational memory."""
        start_time = time.time()
        plan = await self.prepare_execution_plan(
            query=query, db=db, document_id=document_id, chat_history=chat_history,
            use_documents=use_documents, use_web=use_web
        )

        yield {
            "type": "meta",
            "sources": plan["sources"],
            "route": plan["route"],
            "confidence": plan.get("confidence", 0.0),
            "web": plan.get("web"),
            "query_modality": query_modality,
            "context_window": plan.get("context_window", {})
        }

        info: Dict[str, Any] = {}
        full_answer = ""
        async for token in llm_router.stream_response(
            messages=plan["messages"], system_prompt=plan["system_prompt"], info=info
        ):
            full_answer += token
            yield {"type": "token", "token": token}

        latency = round(time.time() - start_time, 3)
        yield {
            "type": "done",
            "latency_seconds": latency,
            "full_answer": full_answer,
            "provider": info.get("provider"),
            "fallback": info.get("fallback", False),
            "context_window": plan.get("context_window", {})
        }


rag_orchestrator = MultimodalRAGOrchestrator()

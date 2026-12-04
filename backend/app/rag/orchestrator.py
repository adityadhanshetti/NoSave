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
from app.providers.ollama_provider import ollama_provider
from app.nlp.query_processor import nlp_query_processor
from app.rag.context_manager import context_compactor
from app.core.prompts import (
    RAG_SYSTEM_PROMPT,
    GENERAL_SYSTEM_PROMPT,
    RAG_PROMPT_TEMPLATE,
    IMAGE_QUERY_RELATION_PROMPT_PREFIX,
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
        for idx, c in enumerate(chunks):
            meta = c.get("metadata") or {}
            header = f"[Source {idx+1}: {c.get('filename')} | Type: {c.get('chunk_type')}"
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

    def _build_grounded_prompt(self, query: str, context_str: str, query_image_str: str = "") -> str:
        """Renders the grounded RAG user prompt (shared by persistent and temporary chats)."""
        return PromptTemplate(
            template=RAG_PROMPT_TEMPLATE,
            input_variables=["context_str", "query_image_str", "question"]
        ).format(
            context_str=context_str,
            query_image_str=query_image_str,
            question=query
        )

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
                if role in ("user", "assistant") and content:
                    messages.append({"role": role, "content": content})

        # Append current user prompt
        messages.append({"role": "user", "content": current_prompt})
        return messages

    async def prepare_execution_plan(
        self,
        query: str,
        db: AsyncSession,
        query_image_bytes: Optional[bytes] = None,
        document_id: Optional[str] = None,
        chat_history: Optional[List[Dict[str, str]]] = None,
        use_documents: bool = True
    ) -> Dict[str, Any]:
        """Prepares execution plan, prompt, messages with memory, and retrieved sources."""
        # 0. User option: Explicitly skip searching uploaded documents
        if not use_documents or document_id in ("none", "null", "false"):
            logger.info("User opted out of document search, answering directly via model", query=query)
            context_info = context_compactor.process_context(GENERAL_SYSTEM_PROMPT, query, chat_history)
            messages = self._build_chat_messages(query, context_info["history"])
            return {
                "is_rag": False,
                "system_prompt": GENERAL_SYSTEM_PROMPT,
                "prompt": query,
                "messages": messages,
                "sources": [],
                "route": "direct_no_docs",
                "context_window": context_info["metrics"]
            }

        query_image_str = ""
        if query_image_bytes:
            logger.info("Analyzing user attached query image via Qwen3-VL")
            user_img_desc = await ollama_provider.analyze_image(
                query_image_bytes,
                prompt=IMAGE_QUERY_RELATION_PROMPT_PREFIX + query
            )
            query_image_str = f"User Attached Image Description:\n{user_img_desc}\n"

        # 1. Fast-path: Greetings and small talk
        if self.is_conversational(query) and not query_image_bytes and not document_id and not chat_history:
            logger.info("Fast-path: Conversational query detected, skipping retrieval", query=query)
            context_info = context_compactor.process_context(GENERAL_SYSTEM_PROMPT, query, chat_history)
            messages = self._build_chat_messages(query, context_info["history"])
            return {
                "is_rag": False,
                "system_prompt": GENERAL_SYSTEM_PROMPT,
                "prompt": query,
                "messages": messages,
                "sources": [],
                "route": "direct_conversation",
                "context_window": context_info["metrics"]
            }

        # 2. Check if any documents are indexed
        has_documents = await self._has_chunks(db)
        if not has_documents and not query_image_bytes:
            logger.info("Fast-path: No indexed documents in database, answering directly with memory", query=query)
            context_info = context_compactor.process_context(GENERAL_SYSTEM_PROMPT, query, chat_history)
            messages = self._build_chat_messages(query, context_info["history"])
            return {
                "is_rag": False,
                "system_prompt": GENERAL_SYSTEM_PROMPT,
                "prompt": query,
                "messages": messages,
                "sources": [],
                "route": "direct_no_docs",
                "context_window": context_info["metrics"]
            }

        # 3. Stage 1: Hybrid Search in pgvector + PostgreSQL FTS
        candidates = await vector_search.search(
            query_text=query,
            db=db,
            top_k=settings.TOP_K_RETRIEVAL,
            document_id=document_id
        )

        max_confidence = max((c.get("confidence_score", c.get("cosine_score", 0.0)) for c in candidates), default=0.0)
        logger.info("Hybrid search top confidence", confidence=max_confidence, count=len(candidates))

        # 4. Confidence Gating: If no relevant matches found, answer with general knowledge & chat memory
        if not candidates or max_confidence < settings.SIMILARITY_THRESHOLD:
            logger.info("Adaptive RAG: Low similarity, answering with general knowledge", confidence=max_confidence)
            prompt = query
            if query_image_str:
                prompt = f"{query_image_str}\n\nQuestion: {query}"
            context_info = context_compactor.process_context(
                GENERAL_SYSTEM_PROMPT, 
                query, 
                chat_history, 
                query_image_str=query_image_str
            )
            messages = self._build_chat_messages(prompt, context_info["history"])
            return {
                "is_rag": False,
                "system_prompt": GENERAL_SYSTEM_PROMPT,
                "prompt": prompt,
                "messages": messages,
                "sources": [],
                "confidence": round(max_confidence, 2),
                "route": "direct_general_knowledge",
                "context_window": context_info["metrics"]
            }

        # 5. Top Hybrid Candidates & Dynamic Context Compaction
        top_chunks = candidates[:settings.TOP_K_RETRIEVAL]

        # NLP Intent Adaptive Prompt Customization
        nlp_q = nlp_query_processor.process(query)
        custom_system_prompt = RAG_SYSTEM_PROMPT + get_intent_prompt_extension(nlp_q.intent)

        # Context Window Metering & Compaction when threshold (75%) is met
        context_info = context_compactor.process_context(
            system_prompt=custom_system_prompt,
            query=query,
            chat_history=chat_history,
            retrieved_chunks=top_chunks,
            query_image_str=query_image_str
        )

        active_chunks = context_info["chunks"]
        context_str = self._format_context(active_chunks)

        prompt = self._build_grounded_prompt(query, context_str, query_image_str)

        messages = self._build_chat_messages(prompt, context_info["history"])

        return {
            "is_rag": True,
            "system_prompt": custom_system_prompt,
            "prompt": prompt,
            "messages": messages,
            "sources": active_chunks,
            "confidence": round(max_confidence, 2),
            "route": "grounded_rag",
            "nlp_intent": nlp_q.intent,
            "nlp_entities": nlp_q.entities,
            "context_window": context_info["metrics"]
        }

    async def answer_query(
        self,
        query: str,
        db: AsyncSession,
        query_image_bytes: Optional[bytes] = None,
        document_id: Optional[str] = None,
        query_modality: str = "text",
        chat_history: Optional[List[Dict[str, str]]] = None,
        use_documents: bool = True,
        log_query: bool = True
    ) -> Dict[str, Any]:
        start_time = time.time()
        logger.info("Executing adaptive multimodal query", query=query, modality=query_modality, history_turns=len(chat_history or []), use_documents=use_documents)

        plan = await self.prepare_execution_plan(
            query=query,
            db=db,
            query_image_bytes=query_image_bytes,
            document_id=document_id,
            chat_history=chat_history,
            use_documents=use_documents
        )

        answer = await ollama_provider.generate_response(
            messages=plan["messages"],
            system_prompt=plan["system_prompt"]
        )

        latency = round(time.time() - start_time, 3)

        # Record query log in PostgreSQL (skipped for temporary chats: zero persistence)
        if log_query:
            try:
                db.add(QueryLog(
                    query_text=query,
                    query_modality=query_modality,
                    answer=answer,
                    retrieved_chunk_ids=[c.get("chunk_id") for c in plan["sources"]],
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
            "latency_seconds": latency,
            "context_window": plan.get("context_window", {}),
            "models_used": {
                "embedding": settings.OLLAMA_EMBED_MODEL if plan["is_rag"] else None,
                "generator": settings.OLLAMA_CHAT_MODEL,
                "vision": settings.OLLAMA_VL_MODEL if query_image_bytes else None
            }
        }

    async def stream_query(
        self,
        query: str,
        db: AsyncSession,
        query_image_bytes: Optional[bytes] = None,
        document_id: Optional[str] = None,
        query_modality: str = "text",
        chat_history: Optional[List[Dict[str, str]]] = None,
        use_documents: bool = True
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Streams the response token by token with full conversational memory."""
        start_time = time.time()
        plan = await self.prepare_execution_plan(
            query=query,
            db=db,
            query_image_bytes=query_image_bytes,
            document_id=document_id,
            chat_history=chat_history,
            use_documents=use_documents
        )

        # Yield metadata first (sources, routing, confidence, context_window, etc.)
        yield {
            "type": "meta",
            "sources": plan["sources"],
            "route": plan["route"],
            "confidence": plan.get("confidence", 0.0),
            "query_modality": query_modality,
            "context_window": plan.get("context_window", {})
        }

        full_answer = ""
        async for token in ollama_provider.stream_response(messages=plan["messages"], system_prompt=plan["system_prompt"]):
            full_answer += token
            yield {"type": "token", "token": token}

        latency = round(time.time() - start_time, 3)
        yield {
            "type": "done", 
            "latency_seconds": latency, 
            "full_answer": full_answer,
            "context_window": plan.get("context_window", {})
        }


rag_orchestrator = MultimodalRAGOrchestrator()

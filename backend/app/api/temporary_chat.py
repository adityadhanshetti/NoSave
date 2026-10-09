import json
import uuid
from pathlib import Path
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, Depends, UploadFile, File, Form, Header, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
import structlog
from app.core.database import get_db
from app.core.config import settings
from app.core.prompts import (
    GENERAL_SYSTEM_PROMPT, 
    RAG_SYSTEM_PROMPT, 
    get_intent_prompt_extension,
    IMAGE_QUERY_RELATION_PROMPT_PREFIX
)
from app.temporary.manager import temporary_session_manager, TemporaryDocument
from app.providers.ollama_provider import ollama_provider
from app.rag.orchestrator import rag_orchestrator
from app.rag.context_manager import context_compactor
from app.retrieval.vector_search import vector_search
from app.nlp.query_processor import nlp_query_processor
from app.ingestion.docling_parser import docling_parser
from app.ingestion.excel_parser import excel_parser
from app.ingestion.image_processor import image_processor

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/temp-chat", tags=["Temporary Chat"])

SPREADSHEET_EXTENSIONS = {".xlsx", ".xls", ".xlsm", ".csv", ".tsv"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}


class CreateTemporarySessionRequest(BaseModel):
    ttl_minutes: Optional[int] = None


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_temporary_chat(payload: CreateTemporarySessionRequest = CreateTemporarySessionRequest()):
    """Create a completely isolated Temporary Chat session with zero permanent storage."""
    session = await temporary_session_manager.create_session(ttl_minutes=payload.ttl_minutes)
    return {
        "success": True,
        "id": session.session_id,
        "session_id": session.session_id,
        "token": session.session_token,
        "session_token": session.session_token,
        "temporary": True,
        "title": "Temporary Chat",
        "created_at": session.created_at.isoformat(),
        "expires_at": session.expires_at().isoformat(),
        "ttl_minutes": session.ttl_minutes,
        "messages": []
    }


@router.get("/{session_id}")
async def get_temporary_chat(
    session_id: str,
    x_session_token: Optional[str] = Header(None, alias="X-Session-Token")
):
    """Retrieve in-memory messages and status of an active temporary session."""
    if not session_id or session_id in ("undefined", "null", "none"):
        return {
            "success": False,
            "session_id": None,
            "temporary": True,
            "messages": [],
            "documents": []
        }

    if not session_id.startswith("temp_"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid temporary session ID."
        )

    session = await temporary_session_manager.get_session(session_id, token=x_session_token)
    if not session:
        if await temporary_session_manager.has_session(session_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: invalid or missing session token for temporary chat."
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Temporary chat session not found or expired."
        )

    return {
        "id": session.session_id,
        "session_id": session.session_id,
        "temporary": True,
        "title": "Temporary Chat",
        "created_at": session.created_at.isoformat(),
        "expires_at": session.expires_at().isoformat(),
        "ttl_minutes": session.ttl_minutes,
        "message_count": len(session.messages),
        "document_count": len(session.documents),
        "messages": session.messages,
        "documents": [doc.to_dict() for doc in session.documents.values()]
    }


@router.delete("/{session_id}")
async def end_temporary_chat(
    session_id: str,
    x_session_token: Optional[str] = Header(None, alias="X-Session-Token")
):
    """End a temporary session and permanently purge all in-memory and disk data."""
    if not session_id or session_id in ("undefined", "null", "none"):
        return {
            "success": True,
            "status": "deleted",
            "temporary": True,
            "message": "No active temporary session to delete."
        }

    if not await temporary_session_manager.has_session(session_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Temporary chat session not found or already deleted."
        )

    deleted = await temporary_session_manager.delete_session(session_id, token=x_session_token)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: invalid session token to end temporary chat."
        )

    return {
        "success": True,
        "status": "deleted",
        "temporary": True,
        "message": "Temporary chat session and all associated files purged."
    }


@router.post("/{session_id}/upload", status_code=status.HTTP_201_CREATED)
async def upload_temporary_file(
    session_id: str,
    file: UploadFile = File(...),
    x_session_token: Optional[str] = Header(None, alias="X-Session-Token")
):
    """Upload an ephemeral document or image strictly into the temporary session scope.
    NEVER saved to permanent uploads directory and NEVER indexed into PostgreSQL.
    """
    session = await temporary_session_manager.get_session(session_id, token=x_session_token)
    if not session:
        if await temporary_session_manager.has_session(session_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: invalid or missing session token for temporary chat."
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Temporary chat session not found or expired."
        )

    filename = file.filename or "temp_file"
    file_ext = Path(filename).suffix.lower()
    temp_doc_id = f"tdoc_{uuid.uuid4().hex[:12]}"
    saved_temp_path = session.temp_dir / f"{temp_doc_id}_{filename}"

    # 1. Save uploaded file ONLY into isolated temporary session directory
    content = await file.read()
    saved_temp_path.write_bytes(content)

    # Detect file type
    if file_ext in IMAGE_EXTENSIONS:
        file_type = "image"
    elif file_ext in SPREADSHEET_EXTENSIONS:
        file_type = "spreadsheet"
    else:
        file_type = "document"

    try:
        # 2. Extract chunks into memory
        raw_chunks = []
        if file_type == "spreadsheet":
            raw_chunks = excel_parser.parse(str(saved_temp_path))
        elif file_type == "document":
            raw_chunks = docling_parser.parse(str(saved_temp_path))
        elif file_type == "image":
            raw_chunks = await image_processor.process(str(saved_temp_path))

        if not raw_chunks:
            raw_chunks = [{
                "content": content.decode("utf-8", errors="ignore")[:4000],
                "chunk_type": "text",
                "page_number": 1,
                "metadata": {}
            }]

        # 3. Generate embeddings for in-memory temporary search
        texts_to_embed = [c["content"] for c in raw_chunks]
        embeddings = await ollama_provider.get_embeddings_batch(texts_to_embed)

        enriched_chunks = []
        for idx, (rc, emb) in enumerate(zip(raw_chunks, embeddings)):
            rc_copy = dict(rc)
            rc_copy["chunk_index"] = idx
            rc_copy["embedding"] = emb
            enriched_chunks.append(rc_copy)

        # 4. Save strictly in-memory within TemporarySession
        temp_doc = TemporaryDocument(
            doc_id=temp_doc_id,
            filename=filename,
            file_type=file_type,
            file_path=saved_temp_path,
            file_size_bytes=len(content),
            chunks=enriched_chunks
        )
        session.add_document(temp_doc)

        logger.info(
            "Uploaded ephemeral document into temporary session",
            session_id=session_id,
            filename=filename,
            chunks=len(enriched_chunks)
        )

        return {
            "success": True,
            "temporary": True,
            "message": f"Temporary file {filename} ready for session query.",
            "data": temp_doc.to_dict()
        }

    except Exception as e:
        logger.error("Failed to process temporary upload", session_id=session_id, error=str(e))
        if saved_temp_path.exists():
            saved_temp_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Temporary file processing failed: {str(e)}"
        )


@router.post("/{session_id}/query/stream")
async def temporary_query_stream(
    session_id: str,
    query: str = Form(...),
    document_id: Optional[str] = Form(None),
    use_documents: bool = Form(True),
    image: Optional[UploadFile] = File(None),
    x_session_token: Optional[str] = Header(None, alias="X-Session-Token"),
    db: AsyncSession = Depends(get_db)
):
    """Execute streaming query inside an isolated temporary chat session.
    NEVER writes messages or responses to PostgreSQL or permanent storage.
    """
    session = await temporary_session_manager.get_session(session_id, token=x_session_token)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Temporary chat session not found or expired."
        )

    image_bytes = await image.read() if image else None
    modality = "image_text" if image_bytes else "text"
    chat_history = session.get_history()

    async def event_generator():
        full_answer = ""
        meta_info = {}
        try:
            # 1. OCR / Vision analysis if temporary image attached
            query_image_str = ""
            if image_bytes:
                user_img_desc = await ollama_provider.analyze_image(
                    image_bytes,
                    prompt=IMAGE_QUERY_RELATION_PROMPT_PREFIX + query
                )
                query_image_str = f"User Attached Image Description:\n{user_img_desc}\n"

            # 2. Check if user explicitly chose NOT to use uploaded documents
            if not use_documents or document_id in ("none", "null", "false"):
                context_info = context_compactor.process_context(GENERAL_SYSTEM_PROMPT, query, chat_history)
                messages = rag_orchestrator._build_chat_messages(query, context_info["history"])
                meta_event = {
                    "type": "meta",
                    "sources": [],
                    "route": "direct_no_docs",
                    "confidence": 1.0,
                    "session_id": session.session_id,
                    "temporary": True,
                    "context_window": context_info["metrics"]
                }
                meta_info = meta_event
                yield f"data: {json.dumps(meta_event)}\n\n"

                async for token in ollama_provider.stream_response(
                    system_prompt=GENERAL_SYSTEM_PROMPT,
                    messages=messages
                ):
                    full_answer += token
                    yield f"data: {json.dumps({'type': 'token', 'token': token})}\n\n"

                done_event = {
                    "type": "done",
                    "latency_seconds": 0.5,
                    "temporary": True,
                    "context_window": context_info["metrics"]
                }
                session.add_message(
                    role="user",
                    content=query,
                    modality=modality
                )
                session.add_message(
                    role="assistant",
                    content=full_answer,
                    route="direct_no_docs",
                    latency=0.5,
                    sources=[],
                    context_window=context_info["metrics"],
                    confidence=1.0
                )
                yield f"data: {json.dumps(done_event)}\n\n"
                return

            # 3. Check if query is conversational greeting
            if rag_orchestrator.is_conversational(query) and not query_image_bytes and not document_id and not chat_history:
                context_info = context_compactor.process_context(GENERAL_SYSTEM_PROMPT, query, chat_history)
                messages = rag_orchestrator._build_chat_messages(query, context_info["history"])
                meta_event = {
                    "type": "meta",
                    "sources": [],
                    "route": "direct_conversation",
                    "confidence": 1.0,
                    "session_id": session.session_id,
                    "temporary": True,
                    "context_window": context_info["metrics"]
                }
                meta_info = meta_event
                yield f"data: {json.dumps(meta_event)}\n\n"

                async for token in ollama_provider.stream_response(
                    system_prompt=GENERAL_SYSTEM_PROMPT,
                    messages=messages
                ):
                    full_answer += token
                    yield f"data: {json.dumps({'type': 'token', 'token': token})}\n\n"

                done_event = {
                    "type": "done",
                    "latency_seconds": 0.5,
                    "temporary": True,
                    "context_window": context_info["metrics"]
                }
                session.add_message(
                    role="user",
                    content=query,
                    modality=modality
                )
                session.add_message(
                    role="assistant",
                    content=full_answer,
                    route="direct_conversation",
                    latency=0.5,
                    sources=[],
                    context_window=context_info["metrics"],
                    confidence=1.0
                )
                yield f"data: {json.dumps(done_event)}\n\n"
                return

            # 3. Hybrid Retrieval:
            # A) Permanent PostgreSQL pgvector documents (read-only search)
            perm_candidates = await vector_search.search(
                query_text=query,
                db=db,
                top_k=settings.TOP_K_RETRIEVAL,
                document_id=document_id if not document_id or not document_id.startswith("tdoc_") else None
            )

            # B) Temporary documents in this session (in-memory cosine similarity search)
            temp_candidates = []
            if session.documents:
                q_emb = await ollama_provider.get_embedding(query)
                temp_candidates = session.search_temporary_chunks(q_emb, top_k=settings.TOP_K_RETRIEVAL)

            # Combine candidates: temporary candidates + permanent candidates
            candidates = []
            if document_id and document_id.startswith("tdoc_"):
                # Filter strictly for specified temporary document
                candidates = [c for c in temp_candidates if c.get("document_id") == document_id]
            else:
                candidates = temp_candidates + perm_candidates
                candidates.sort(key=lambda x: x.get("confidence_score", 0.0), reverse=True)

            max_confidence = max((c.get("confidence_score", 0.0) for c in candidates), default=0.0)
            is_grounded = bool(candidates) and max_confidence >= settings.SIMILARITY_THRESHOLD

            nlp_q = nlp_query_processor.process(query)

            if not is_grounded:
                # Direct general knowledge response
                context_info = context_compactor.process_context(
                    GENERAL_SYSTEM_PROMPT, 
                    query, 
                    chat_history,
                    query_image_str=query_image_str
                )
                prompt = query_image_str + query if query_image_str else query
                messages = rag_orchestrator._build_chat_messages(prompt, context_info["history"])
                
                meta_event = {
                    "type": "meta",
                    "sources": [],
                    "route": "direct_general_knowledge",
                    "confidence": round(max_confidence, 2),
                    "session_id": session.session_id,
                    "temporary": True,
                    "context_window": context_info["metrics"]
                }
                meta_info = meta_event
                yield f"data: {json.dumps(meta_event)}\n\n"

                async for token in ollama_provider.stream_response(
                    system_prompt=GENERAL_SYSTEM_PROMPT,
                    messages=messages
                ):
                    full_answer += token
                    yield f"data: {json.dumps({'type': 'token', 'token': token})}\n\n"

                done_event = {
                    "type": "done",
                    "latency_seconds": 0.8,
                    "temporary": True,
                    "context_window": context_info["metrics"]
                }
                session.add_message(role="user", content=query, modality=modality)
                session.add_message(
                    role="assistant",
                    content=full_answer,
                    route="direct_general_knowledge",
                    latency=0.8,
                    sources=[],
                    context_window=context_info["metrics"],
                    confidence=round(max_confidence, 2)
                )
                yield f"data: {json.dumps(done_event)}\n\n"
                return

            # 4. Grounded RAG with Temporary and Permanent Sources
            top_chunks = candidates[:settings.TOP_K_RETRIEVAL]
            custom_sys_prompt = RAG_SYSTEM_PROMPT + get_intent_prompt_extension(nlp_q.intent)

            context_info = context_compactor.process_context(
                system_prompt=custom_sys_prompt,
                query=query,
                chat_history=chat_history,
                retrieved_chunks=top_chunks,
                query_image_str=query_image_str
            )
            active_chunks = context_info["chunks"]
            context_str = rag_orchestrator._format_context(active_chunks)

            grounded_prompt = rag_orchestrator._build_grounded_prompt(
                query=query,
                context_str=context_str,
                query_image_str=query_image_str
            )
            messages = rag_orchestrator._build_chat_messages(grounded_prompt, context_info["history"])

            sources_summary = [
                {
                    "chunk_id": c.get("chunk_id"),
                    "document_id": c.get("document_id"),
                    "filename": c.get("filename"),
                    "content": c.get("content"),
                    "cosine_score": c.get("cosine_score"),
                    "confidence_score": c.get("confidence_score"),
                    "chunk_type": c.get("chunk_type"),
                    "page_number": c.get("page_number"),
                    "temporary": bool(c.get("match_type") == "temporary_document")
                }
                for c in active_chunks
            ]

            meta_event = {
                "type": "meta",
                "sources": sources_summary,
                "route": "grounded_rag",
                "confidence": round(max_confidence, 2),
                "session_id": session.session_id,
                "temporary": True,
                "context_window": context_info["metrics"]
            }
            meta_info = meta_event
            yield f"data: {json.dumps(meta_event)}\n\n"

            async for token in ollama_provider.stream_response(
                system_prompt=custom_sys_prompt,
                messages=messages
            ):
                full_answer += token
                yield f"data: {json.dumps({'type': 'token', 'token': token})}\n\n"

            done_event = {
                "type": "done",
                "latency_seconds": 1.2,
                "temporary": True,
                "context_window": context_info["metrics"]
            }

            # Persist ONLY into in-memory TemporarySession
            session.add_message(
                role="user",
                content=query,
                modality=modality
            )
            session.add_message(
                role="assistant",
                content=full_answer,
                route="grounded_rag",
                latency=1.2,
                sources=sources_summary,
                context_window=context_info["metrics"],
                confidence=round(max_confidence, 2)
            )

            yield f"data: {json.dumps(done_event)}\n\n"

        except Exception as e:
            logger.error("Temporary stream query error", session_id=session_id, error=str(e))
            yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/{session_id}/query/text")
async def temporary_query_text(
    session_id: str,
    query: str = Form(...),
    document_id: Optional[str] = Form(None),
    use_documents: bool = Form(True),
    image: Optional[UploadFile] = File(None),
    x_session_token: Optional[str] = Header(None, alias="X-Session-Token"),
    db: AsyncSession = Depends(get_db)
):
    """Execute non-streaming text query inside temporary chat session."""
    session = await temporary_session_manager.get_session(session_id, token=x_session_token)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Temporary chat session not found or expired."
        )

    image_bytes = await image.read() if image else None
    modality = "image_text" if image_bytes else "text"
    chat_history = session.get_history()

    # Search temporary documents in session (if enabled)
    temp_candidates = []
    if use_documents and session.documents and document_id not in ("none", "null", "false"):
        q_emb = await ollama_provider.get_embedding(query)
        temp_candidates = session.search_temporary_chunks(q_emb, top_k=settings.TOP_K_RETRIEVAL)

    # Search permanent documents (read-only, if enabled)
    perm_candidates = []
    if use_documents and document_id not in ("none", "null", "false"):
        perm_candidates = await vector_search.search(
            query_text=query,
            db=db,
            top_k=settings.TOP_K_RETRIEVAL,
            document_id=document_id if not document_id or not document_id.startswith("tdoc_") else None
        )

    candidates = temp_candidates + perm_candidates
    candidates.sort(key=lambda x: x.get("confidence_score", 0.0), reverse=True)

    result = await rag_orchestrator.answer_query(
        query=query,
        db=db,
        query_image_bytes=image_bytes,
        document_id=document_id,
        query_modality=modality,
        chat_history=chat_history,
        use_documents=use_documents
    )

    # Add turn ONLY to in-memory session
    user_msg = session.add_message(role="user", content=query, modality=modality)
    asst_msg = session.add_message(
        role="assistant",
        content=result.get("answer", ""),
        route=result.get("route"),
        latency=result.get("latency_seconds"),
        sources=result.get("sources", []),
        context_window=result.get("context_window", {}),
        confidence=result.get("confidence")
    )

    return {
        "success": True,
        "temporary": True,
        "session_id": session.session_id,
        "data": result
    }

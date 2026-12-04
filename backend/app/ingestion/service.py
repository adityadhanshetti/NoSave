import os
import uuid
from pathlib import Path
from typing import Dict, Any, List
import structlog
from fastapi import UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.security import read_validated_upload
from app.storage.models import Document, DocumentChunk
from app.ingestion.docling_parser import docling_parser
from app.ingestion.excel_parser import excel_parser
from app.providers.ollama_provider import ollama_provider
from app.storage.vectors import encode_embedding, vector_index

logger = structlog.get_logger(__name__)

SPREADSHEET_EXTENSIONS = {".xlsx", ".xls", ".xlsm", ".xlsb", ".csv", ".tsv"}


class IngestionService:
    """Orchestrates file upload, text extraction, embedding generation (Ollama) and persistence
    in the embedded SQLite database (float32 embeddings + FTS5 keyword index).
    Supported: documents (PDF/DOCX/PPTX/TXT/MD/HTML) and spreadsheets (XLSX/XLS/CSV/TSV). Text only.
    """

    def __init__(self):
        self.upload_dir = Path(settings.UPLOAD_DIR)
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    def detect_file_type(self, filename: str) -> str:
        ext = Path(filename).suffix.lower()
        if ext in SPREADSHEET_EXTENSIONS:
            return "spreadsheet"
        return "document"

    async def ingest_file(self, upload_file: UploadFile, db: AsyncSession) -> Dict[str, Any]:
        # 1. Validate (extension + size) and sanitize filename, then save to disk
        filename, content = await read_validated_upload(upload_file)
        file_ext = Path(filename).suffix.lower()
        unique_name = f"{uuid.uuid4().hex}_{filename}"
        saved_path = self.upload_dir / unique_name
        file_size = len(content)
        saved_path.write_bytes(content)

        file_type = self.detect_file_type(filename)
        mime_type = upload_file.content_type or "application/octet-stream"

        # 2. Register Document record
        doc_record = Document(
            filename=filename,
            file_type=file_type,
            mime_type=mime_type,
            file_path=str(saved_path),
            file_size_bytes=file_size,
            status="processing",
            metadata_json={"original_extension": file_ext}
        )
        db.add(doc_record)
        await db.commit()
        await db.refresh(doc_record)

        try:
            # 3. Extract chunks based on modality
            raw_chunks: List[Dict[str, Any]] = []
            if file_type == "spreadsheet":
                raw_chunks = excel_parser.parse(str(saved_path))
            elif file_type == "document":
                raw_chunks = docling_parser.parse(str(saved_path))

            if not raw_chunks:
                raise ValueError("No extractable content or chunks found in file.")

            # 4. Generate embeddings via the configured Ollama embedding model
            texts_to_embed = [c["content"] for c in raw_chunks]
            logger.info("Generating embeddings for chunks", count=len(texts_to_embed), model=settings.OLLAMA_EMBED_MODEL)
            embeddings = await ollama_provider.get_embeddings_batch(texts_to_embed)

            # 5. Persist DocumentChunk records (SQLite) and mirror text into the FTS5 index
            chunk_entities = []
            for idx, (raw_c, emb) in enumerate(zip(raw_chunks, embeddings)):
                chunk_obj = DocumentChunk(
                    document_id=doc_record.id,
                    chunk_index=idx,
                    chunk_type=raw_c.get("chunk_type", "text"),
                    content=raw_c["content"],
                    metadata_json=raw_c.get("metadata", {}),
                    embedding=encode_embedding(emb),
                    page_number=raw_c.get("page_number"),
                    timestamp_start=raw_c.get("timestamp_start"),
                    timestamp_end=raw_c.get("timestamp_end")
                )
                chunk_entities.append(chunk_obj)

            db.add_all(chunk_entities)
            await db.flush()  # assigns chunk ids
            for ch in chunk_entities:
                await db.execute(
                    text("INSERT INTO chunks_fts (content, chunk_id, document_id) VALUES (:c, :i, :d)"),
                    {"c": ch.content, "i": ch.id, "d": doc_record.id}
                )
            doc_record.status = "indexed"
            # Reassign (not mutate) so SQLAlchemy detects the JSON change
            doc_record.metadata_json = {**(doc_record.metadata_json or {}), "chunks_count": len(chunk_entities)}
            await db.commit()
            vector_index.invalidate()

            logger.info("Successfully indexed document", doc_id=doc_record.id, chunks=len(chunk_entities))

            return {
                "document_id": doc_record.id,
                "filename": filename,
                "file_type": file_type,
                "chunks_indexed": len(chunk_entities),
                "status": "indexed"
            }

        except Exception as e:
            logger.error("Ingestion failed for file", filename=filename, error=str(e))
            doc_record.status = "failed"
            doc_record.error_message = str(e)
            await db.commit()
            raise RuntimeError(f"File ingestion failed: {e}")


ingestion_service = IngestionService()

from typing import List, Dict, Any
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
import structlog
from app.core.database import get_db
from app.ingestion.service import ingestion_service

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/ingest", tags=["Ingestion"])


@router.post("/file", status_code=status.HTTP_201_CREATED)
async def ingest_single_file(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db)
) -> Dict[str, Any]:
    """Ingest a single document (PDF/DOCX/PPTX/TXT/MD/HTML) or spreadsheet (XLSX/CSV) file.
    Extracts text, computes embeddings via the local Ollama embedding model, and indexes it
    in the embedded SQLite database.
    """
    try:
        result = await ingestion_service.ingest_file(upload_file=file, db=db)
        return {
            "success": True,
            "message": f"Successfully indexed {result.get('filename', file.filename)}",
            "data": result
        }
    except HTTPException:
        raise
    except Exception as e:
        # Details go to the log, not to the client
        logger.error("API file ingestion error", error=str(e), filename=file.filename)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ingestion failed. See server logs for details."
        )


@router.post("/batch", status_code=status.HTTP_201_CREATED)
async def ingest_batch_files(
    files: List[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db)
) -> Dict[str, Any]:
    """Ingest multiple multimodal files in batch."""
    results = []
    errors = []

    for file in files:
        try:
            res = await ingestion_service.ingest_file(upload_file=file, db=db)
            results.append(res)
        except HTTPException as he:
            errors.append({"filename": file.filename, "error": he.detail})
        except Exception as e:
            logger.error("Batch ingestion error", error=str(e), filename=file.filename)
            errors.append({"filename": file.filename, "error": "Ingestion failed."})

    return {
        "success": len(errors) == 0,
        "processed_count": len(results),
        "failed_count": len(errors),
        "results": results,
        "errors": errors
    }

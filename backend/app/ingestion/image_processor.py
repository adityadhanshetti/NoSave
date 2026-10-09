from pathlib import Path
from typing import List, Dict, Any
import structlog
from app.providers.ollama_provider import ollama_provider
from app.core.prompts import IMAGE_INGESTION_ANALYSIS_PROMPT

logger = structlog.get_logger(__name__)


class ImageProcessor:
    """Processor for images (PNG, JPG, WEBP, etc.) utilizing Qwen3-VL:4b
    to extract rich visual understanding, OCR text, and semantic context.
    """

    async def process(self, file_path: str) -> List[Dict[str, Any]]:
        path = Path(file_path)
        image_bytes = path.read_bytes()
        prompt = IMAGE_INGESTION_ANALYSIS_PROMPT

        try:
            logger.info("Processing image via Qwen3-VL", file=str(path))
            description = await ollama_provider.analyze_image(image_bytes, prompt=prompt)

            content = (
                f"### Image: {path.name}\n"
                f"**Visual Analysis & OCR (Qwen3-VL)**:\n{description}"
            )

            return [{
                "content": content,
                "chunk_type": "image_caption",
                "page_number": None,
                "metadata": {
                    "source": path.name,
                    "file_format": path.suffix.lower(),
                    "file_size": len(image_bytes)
                }
            }]
        except Exception as e:
            logger.error("Image processing failed", error=str(e), file=file_path)
            raise RuntimeError(f"Image analysis error: {e}")


image_processor = ImageProcessor()

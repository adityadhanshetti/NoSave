import logging
import os
from pathlib import Path
from typing import List, Dict, Any
import structlog
from app.nlp.normalizer import normalize_text
from app.nlp.tokenizers import chunk_by_sentences
from app.nlp.entity_extractor import extract_chunk_nlp_features

# Ensure Docling and Hugging Face Hub remain strictly offline with zero external network requests
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "0"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

# Silence noisy RapidOCR empty-detection warnings on graphics/charts
logging.getLogger("RapidOCR").setLevel(logging.ERROR)

logger = structlog.get_logger(__name__)


class DoclingParser:
    """Document parser leveraging Docling + NLP text processing.
    - Resolves typographic ligatures, de-hyphenates line breaks, and normalizes unicode.
    - Segments text using NLTK punkt sentence boundaries with context overlap.
    - Extracts named entities, course codes, and TF-IDF keyphrases for rich metadata.
    """

    def __init__(self):
        self._converter = None

    def _get_converter(self):
        if self._converter is None:
            try:
                from docling.document_converter import DocumentConverter, PdfFormatOption
                from docling.datamodel.pipeline_options import PdfPipelineOptions
                from docling.datamodel.base_models import InputFormat

                pdf_options = PdfPipelineOptions()
                pdf_options.do_ocr = False
                pdf_options.do_table_structure = True

                self._converter = DocumentConverter(
                    format_options={
                        InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_options)
                    }
                )
            except Exception as e:
                logger.warning("Could not initialize Docling DocumentConverter directly.", error=str(e))
                self._converter = None
        return self._converter

    def parse(self, file_path: str) -> List[Dict[str, Any]]:
        """Parses document and returns a list of NLP-enriched semantic chunks with metadata."""
        converter = self._get_converter()
        path = Path(file_path)

        if converter is None:
            logger.info("Using fallback text reader for document", file=str(path))
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                content = f"Content of {path.name}"
            norm_content = normalize_text(content[:2500])
            nlp_feats = extract_chunk_nlp_features(norm_content)
            return [{
                "content": norm_content,
                "chunk_type": "text",
                "page_number": 1,
                "metadata": {
                    "source": path.name,
                    "fallback": True,
                    "nlp_keywords": nlp_feats.get("keywords", []),
                    "entities": nlp_feats.get("entities", {})
                }
            }]

        try:
            conv_result = converter.convert(path)
            doc = conv_result.document
            markdown_text = doc.export_to_markdown()

            if len(markdown_text.strip()) < 50:
                try:
                    from docling.document_converter import DocumentConverter
                    ocr_conv = DocumentConverter()
                    ocr_res = ocr_conv.convert(path)
                    doc = ocr_res.document
                    markdown_text = doc.export_to_markdown()
                except Exception as ocr_err:
                    logger.debug("Scanned PDF OCR fallback skipped", error=str(ocr_err))

            # NLP Normalization (Unicode NFKC, ligatures, de-hyphenation)
            clean_markdown = normalize_text(markdown_text)

            chunks: List[Dict[str, Any]] = []
            paragraphs = [p.strip() for p in clean_markdown.split("\n\n") if p.strip()]
            current_chunk = ""
            current_section = ""
            chunk_idx = 0

            for p in paragraphs:
                if p.startswith("#"):
                    clean_h = p.split("\n")[0].strip()
                    if len(clean_h) < 100:
                        current_section = clean_h

                if len(p) < 60 and not p.startswith("|"):
                    current_chunk += ("\n\n" + p if current_chunk else p)
                    continue

                # If single paragraph is large, apply sentence-window chunking
                if len(p) > 1200 and not p.startswith("|"):
                    if current_chunk:
                        chunk_text = current_chunk
                        if current_section and current_section not in chunk_text:
                            chunk_text = f"[{current_section}]\n{chunk_text}"
                        nlp_meta = extract_chunk_nlp_features(chunk_text)
                        chunks.append({
                            "content": chunk_text,
                            "chunk_type": "text",
                            "page_number": 1,
                            "metadata": {
                                "source": path.name,
                                "section": current_section,
                                "chunk_index": chunk_idx,
                                "nlp_keywords": nlp_meta.get("keywords", []),
                                "entities": nlp_meta.get("entities", {})
                            }
                        })
                        chunk_idx += 1
                        current_chunk = ""

                    sent_subchunks = chunk_by_sentences(p, max_chars=1000, overlap_sentences=1)
                    for sc in sent_subchunks:
                        sub_text = f"[{current_section}]\n{sc}" if current_section and current_section not in sc else sc
                        nlp_meta = extract_chunk_nlp_features(sub_text)
                        chunks.append({
                            "content": sub_text,
                            "chunk_type": "text",
                            "page_number": 1,
                            "metadata": {
                                "source": path.name,
                                "section": current_section,
                                "chunk_index": chunk_idx,
                                "nlp_keywords": nlp_meta.get("keywords", []),
                                "entities": nlp_meta.get("entities", {})
                            }
                        })
                        chunk_idx += 1
                    continue

                if len(current_chunk) + len(p) < 1000:
                    current_chunk += ("\n\n" + p if current_chunk else p)
                else:
                    if current_chunk:
                        chunk_text = current_chunk
                        if current_section and current_section not in chunk_text:
                            chunk_text = f"[{current_section}]\n{chunk_text}"

                        nlp_meta = extract_chunk_nlp_features(chunk_text)
                        chunks.append({
                            "content": chunk_text,
                            "chunk_type": "text",
                            "page_number": 1,
                            "metadata": {
                                "source": path.name,
                                "section": current_section,
                                "chunk_index": chunk_idx,
                                "nlp_keywords": nlp_meta.get("keywords", []),
                                "entities": nlp_meta.get("entities", {})
                            }
                        })
                        chunk_idx += 1
                    current_chunk = p

            if current_chunk:
                chunk_text = current_chunk
                if current_section and current_section not in chunk_text:
                    chunk_text = f"[{current_section}]\n{chunk_text}"

                nlp_meta = extract_chunk_nlp_features(chunk_text)
                chunks.append({
                    "content": chunk_text,
                    "chunk_type": "text",
                    "page_number": 1,
                    "metadata": {
                        "source": path.name,
                        "section": current_section,
                        "chunk_index": chunk_idx,
                        "nlp_keywords": nlp_meta.get("keywords", []),
                        "entities": nlp_meta.get("entities", {})
                    }
                })

            return chunks

        except Exception as e:
            logger.error("Docling document conversion failed", error=str(e), file=file_path)
            raise RuntimeError(f"Docling parsing error: {e}")


docling_parser = DoclingParser()

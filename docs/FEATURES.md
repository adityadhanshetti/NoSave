# Platform Features & Capabilities

Comprehensive overview of the Multimodal RAG platform capabilities.

---

## 1. Multimodal File Ingestion
- **Documents (PDF, DOCX, PPTX, TXT, MD)**:
  - Structured extraction using **Docling**.
  - Markdown table extraction with formatting preserved.
  - Page-numbered chunking with semantic boundaries.
- **Images (PNG, JPG, WEBP, BMP)**:
  - Visual description and scene semantics via **Qwen3-VL:4b** (Ollama).
  - Optical Character Recognition (OCR) for text in infographics, receipts, and diagrams.
  - Image metadata stored alongside 2560-dimensional vector embeddings.

---

## 2. Flexible Query Modes
- **Text Queries**:
  - Ask questions about any uploaded document or image.
  - Grounded multimodal context retrieval.
  - Conversational memory: automatically recalls previous messages and context in the session.
- **Image-Assisted Text Queries**:
  - Attach an image alongside a text question for visual grounding and cross-referencing against ingested data.
- **Real-Time Token Streaming**:
  - Progressive Server-Sent Events (SSE) token streaming for immediate response generation.

---

## 3. High-Precision Vector Retrieval
- **pgvector Cosine Distance Retrieval**:
  - Fast HNSW cosine similarity search across 2560-dimensional embeddings in **pgvector** (`<=>` distance).
  - Configurable similarity threshold gating (`SIMILARITY_THRESHOLD: 0.28`) to distinguish grounded knowledge queries from conversational greetings.
  - Direct retrieval without redundant cross-encoder latency (<1.5s total turnaround).

---

## 4. Production-Ready Architecture
- 100% local Ollama model ecosystem (`qwen3-embedding:4b`, `qwen3:4b`, `qwen3-vl:4b`).
- Zero Hugging Face downloads, zero external cloud dependencies.
- Dockerized PostgreSQL 16 + pgvector storage on host port `5433`.
- Persistent chat sessions and conversation turns stored directly in PostgreSQL.
- Modern dark-mode React interface with Markdown rendering and code formatting.

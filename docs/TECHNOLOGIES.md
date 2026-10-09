# Technology Stack & Model Ecosystem

This document outlines the core components, model ecosystem, and libraries powering the production Multimodal RAG backend.

---

## 1. AI Models Specification

| Component | Model Identifier | Provider / Runtime | Purpose |
| :--- | :--- | :--- | :--- |
| **Multimodal Embedding** | `qwen3-embedding:4b` | Local Ollama | Generates dense 2560-dim vector representations across text, document chunks, and visual descriptions. |
| **Main SLM (Reasoning)** | `qwen3:4b` | Local Ollama | Primary small language model for synthesis, reasoning, answering questions, and contextual summarization. |
| **Vision Model** | `qwen3-vl:4b` | Local Ollama | Vision-language model performing OCR, diagram interpretation, object detection, and deep visual captioning. |

---

## 2. Infrastructure & Storage

- **PostgreSQL 16 with `pgvector`**:
  - Runs in a lightweight Docker container (`pgvector/pgvector:pg16`).
  - Stores relational entity tables (documents, chunks, sessions, metadata) alongside vector embeddings.
  - HNSW indexing enabled for fast sub-linear vector retrieval with cosine distance metric.

---

## 3. Orchestration & Parsing Frameworks

- **LangChain & LangChain-Ollama**:
  - Orchestrates prompt composition, document transformations, retrieval pipelines, and model chaining.
- **Docling**:
  - Specialized document parser capable of parsing PDF, DOCX, PPTX, and HTML.
  - Automatically identifies document structures, headers, nested lists, and Markdown tables.

---

## 4. Backend Server & Architecture

- **FastAPI**: Modern, high-performance async Python framework.
- **SQLAlchemy 2.0 + asyncpg**: Fully asynchronous PostgreSQL ORM with native `pgvector` dialect support.
- **Pydantic v2**: Type enforcement, request/response validation, and settings management.
- **Docker Compose**: Containerized database deployment with persistent volumes and healthchecks.

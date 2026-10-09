# Multimodal RAG Architecture & Flow

This document details the end-to-end architecture and operational data flow of the Multimodal Retrieval-Augmented Generation (RAG) platform. The system ingests and indexes documents (PDF, DOCX, TXT, MD) and images, and supports text and vision queries using 100% local Ollama models and Dockerized vector storage.

---

## 1. High-Level System Architecture

```mermaid
flowchart TD
    subgraph ClientLayer["Clients & User Interface"]
        UQText["Text Query (+ optional Image)"]
        UUpload["File Ingestion (Docs, Images)"]
    end

    subgraph APILayer["FastAPI Production Backend"]
        RouterIngest["/api/ingest/*"]
        RouterQuery["/api/query/*"]
        RouterDocs["/api/documents/*"]
        RouterChats["/api/chats/*"]
    end

    subgraph IngestionEngines["Multimodal Ingestion Pipeline"]
        DocParser["Docling Document Parser\n(Tables, Markdown, Hierarchy)"]
        VisionProc["Qwen3-VL:4b (Ollama)\n(Deep Captioning, OCR, Spatial Metadata)"]
    end

    subgraph EmbeddingEngine["Embedding Generation"]
        OllamaEmbed["qwen3-embedding:4b (Ollama)\n(Unified Multimodal 2560-dim Embeddings)"]
    end

    subgraph StorageEngine["Docker pgvector (PostgreSQL 16)"]
        DBRelational["Relational Tables\n(documents, chunks, sessions, messages)"]
        DBVector["pgvector (HNSW Index)\n(2560-dim Embeddings with <=> Cosine Metric)"]
    end

    subgraph RetrievalEngine["Direct Vector Retrieval Pipeline"]
        VectorSearch["pgvector Cosine Similarity Retrieval\n(Top-K Chunks with Similarity Threshold)"]
    end

    subgraph GenerationEngine["LangChain Orchestration & Synthesis"]
        PromptEngine["Multimodal Prompt Context Builder"]
        Generator["Qwen3:4b SLM (Ollama)\n(Progressive SSE Token Streaming)"]
    end

    UQText --> RouterQuery
    UUpload --> RouterIngest

    RouterIngest --> DocParser
    RouterIngest --> VisionProc

    DocParser --> OllamaEmbed
    VisionProc --> OllamaEmbed

    OllamaEmbed --> DBVector
    RouterIngest --> DBRelational

    RouterQuery --> VectorSearch
    VectorSearch --> DBVector
    VectorSearch --> PromptEngine
    PromptEngine --> Generator
    Generator --> RouterQuery
```

---

## 2. Ingestion Pipeline Details

The system handles two distinct media types:

### A. Document Ingestion (PDF, DOCX, PPTX, HTML, TXT, MD)
1. **Parser**: Processed using **Docling** (`DocumentConverter`).
2. **Extraction**:
   - Preserves document hierarchy (headers, paragraphs, bullet points).
   - Accurately converts tables into structured Markdown tables.
   - Extracts embedded figures/images for secondary visual processing.
3. **Chunking**: Semantic recursive chunking respecting document sections with chunk overlap.
4. **Embedding**: Generated via `qwen3-embedding:4b` in local Ollama.

### B. Image Ingestion (PNG, JPG, WEBP)
1. **Visual Perception**: Passed through **Qwen3-VL:4b** via local Ollama.
2. **Feature Extraction**:
   - Comprehensive semantic description of visual content.
   - Optical Character Recognition (OCR) for all embedded text, charts, diagrams, and signs.
   - Object inventory and context labeling.
3. **Indexing**: The enriched caption/OCR context and visual representations are vectorized via `qwen3-embedding:4b` and stored in pgvector.

---

## 3. Storage Layer: Docker + PostgreSQL + pgvector

The vector and relational storage runs in Docker using the official `pgvector/pgvector:pg16` image on host port `5433`.

### Why pgvector?
- **Unified ACID Storage**: Stores binary file references, chunk metadata, persistent chat sessions, messages, and vector embeddings in a single database.
- **HNSW Indexing**: Uses Hierarchical Navigable Small World (HNSW) indexing for fast approximate nearest neighbor search with cosine distance (`vector_cosine_ops`).
- **Relational Filtering**: Allows hybrid SQL queries filtering by document ID, media type, date, or user permissions alongside vector similarity.

---

## 4. Retrieval & Generation Pipeline

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant API as FastAPI Gateway
    participant Embed as qwen3-embedding (Ollama)
    participant PG as PostgreSQL (pgvector)
    participant LC as LangChain Orchestrator
    participant SLM as Qwen3:4b (Ollama)

    User->>API: Text Query (+ optional user image)

    API->>Embed: Embed Query Text
    Embed-->>API: 2560-dim Query Vector

    API->>PG: Cosine Distance Search (<=>) Top-K Chunks
    PG-->>API: Relevant Chunks (Text, Tables, Image Captions)

    API->>LC: Build Augmented Multimodal Context + Chat History
    LC->>SLM: Generate Response with Grounded Context (Streaming)
    SLM-->>LC: Token Stream
    LC-->>API: SSE Data Chunks
    API-->>User: Progressive SSE Stream + Source Citations
```

---

## 5. Security and Production Readiness
- **100% Local Inference**: Zero cloud telemetry, zero external Hugging Face downloads.
- **Async Execution**: Non-blocking asynchronous endpoints with `asyncpg` and `httpx`.
- **Model Lazy Loading & Singleton Lifecycle**: Models run efficiently via local Ollama with GPU acceleration.
- **Persistent Chat Memory**: Chat sessions and turn-by-turn conversational history persist directly in PostgreSQL.

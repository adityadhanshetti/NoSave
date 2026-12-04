# NOSave: private chat with your documents (100% local)

Ask questions about your PDFs, Word files, slides, notes and spreadsheets. Everything runs on your
laptop: no cloud, no account, no GPU, no Docker, no database server.

## Quick start

| OS | Do this |
|---|---|
| Windows | Double-click `start.bat` |
| macOS / Linux | `./start.sh` |

The launcher (`launcher.py`) sets itself up on first run: creates a private Python environment,
installs [Ollama](https://ollama.com) if missing, **detects your RAM and downloads the right small
models**, builds the web UI (needs Node.js once), then opens http://127.0.0.1:8000.
Later runs start in seconds.

Requirements: Python 3.10+, ~5 GB free disk, internet for the first run only.

## Works on any laptop

Models are chosen from detected RAM (`backend/app/core/hardware.py`); override with `PROFILE=` in `backend/.env`.

| RAM | Profile | Chat model | Embeddings | Context |
|---|---|---|---|---|
| < 11 GB | light | qwen3:1.7b | nomic-embed-text | 4k |
| 11-15 GB | standard | qwen3:4b | nomic-embed-text | 8k |
| 15-30 GB | performance | qwen3:4b | nomic-embed-text | 16k |
| 30+ GB | workstation | qwen3:8b | nomic-embed-text | 16k |

## What changed from the earlier version
- **Text RAG only** (no image input / vision model).
- **SQLite** (one file, `backend/data/nosave.db`) replaces PostgreSQL + pgvector. Vectors are searched
  with numpy; keywords with SQLite FTS5; results are fused (RRF) and reranked.
- Thinking mode is off for faster answers on CPU.
- Chat look inspired by [Colibri](https://github.com/JustVugg/colibri)'s interface (palette values and
  layout ideas only; no Colibri code is included).

## Developer mode
```
cd backend && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
uvicorn app.main:app --reload          # API on :8000
cd frontend && npm install && npm run dev   # UI on :5173 (proxies /api)
```
Optional security: set `API_KEY` (clients then send `X-API-Key`), `CORS_ORIGINS`, `MAX_FILE_SIZE_MB`.

> `docs/*.md` still describe the old PostgreSQL/multimodal design and need updating.

## Model routing: Colibri first, Ollama fallback
Chat answers go to [Colibri](https://github.com/JustVugg/colibri) (`COLIBRI_BASE_URL`) when it is running; if it is
down, slow to start or errors before the first token, NOSave transparently uses Ollama and skips Colibri for
`COLIBRI_COOLDOWN_SECONDS`. If it fails *mid-answer* the error is shown instead of silently restarting. Embeddings always
use Ollama. `GET /health` shows which backends are reachable; each answer shows which one produced it.

## Web search (optional)
Toggle **Web** in the composer. Providers are tried in order: Tavily (`TAVILY_API_KEY`), your SearXNG (`SEARXNG_URL`),
then keyless DuckDuckGo. Web text is treated as untrusted (prompt-injection phrases are stripped), results are cited as
[W1], [W2]. Web search is never used in temporary chats.

## Privacy gate (PII)
Everything that could leave the machine passes `app/security/pii.py` first (emails, phones, cards with Luhn check, SSN,
Aadhaar with Verhoeff check, PAN, IBAN, API keys/passwords/private keys, names after cues like "my name is", addresses, ...):
* web queries: personal data is removed; card numbers, keys, SSN/Aadhaar etc. **block** the search entirely;
* remote model endpoints (only with `ALLOW_REMOTE_LLM=true`): prompts are pseudonymised (`<EMAIL_1>`) and restored locally;
* the UI shows the exact query that was sent and whether anything was removed.
Regex/checksum detection is fast and dependency-free but not perfect (free-text names/addresses can be missed).

## Tests
`cd backend && .venv/Scripts/python.exe -m pytest` (no Ollama, Colibri or internet needed; they are mocked).

# NOSave setup guide (Windows, Colibri + Ollama)

Target machine: 17 GB RAM, RTX 5060 Laptop (9 GB), NVMe disk. Total time is dominated by the model downloads.

```
Browser  ->  NOSave (port 8100)  ->  Colibri (port 8000)   chat model, tried first
                                  ->  Ollama (port 11434)   embeddings + fallback chat model
```

## 1. Let Colibri finish installing
1. Leave the Colibri setup window open until the engine and the Flint model (about 18 GB) finish downloading. If it stops, run `START-HERE.bat` again and it resumes.
2. When it prints `OpenAI base URL: http://127.0.0.1:8000/v1`, Colibri is running. Keep that window open.
3. Check it: open http://127.0.0.1:8000/v1/models in a browser. You should see JSON listing a model.
4. Close heavy programs first. Only 2.6 GB of RAM was free when you ran it, and Flint needs about 11 GB of RAM plus the GPU.

Next time: run `START-HERE.bat` in the Colibri folder. `c\coli.cmd status` and `c\coli.cmd stop` check and stop it.

## 2. Prepare Ollama (embeddings and fallback)
Ollama turns your documents into searchable vectors and answers when Colibri is down.

```powershell
ollama pull nomic-embed-text
ollama pull qwen3:4b
```

`nomic-embed-text` is small (about 270 MB). Your current `qwen3-embedding:4b` also works but uses about 2.5 GB of RAM, which competes with Colibri.

## 3. Fix `backend\.env`
Your existing file has old PostgreSQL settings, `DEBUG=True` and `HOST=0.0.0.0` (open to your network). Replace the whole file `D:\NoSave\backend\.env` with:

```
PORT=8100
HOST=127.0.0.1
DEBUG=False

OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_EMBED_MODEL=nomic-embed-text
OLLAMA_CHAT_MODEL=qwen3:4b

# Colibri listens on 8000 (its default)
COLIBRI_ENABLED=true
COLIBRI_BASE_URL=http://127.0.0.1:8000/v1
COLIBRI_READ_TIMEOUT=180

PII_ENABLED=true
WEB_SEARCH_ENABLED=true
TAVILY_API_KEY=
```

Notes:
- `PORT=8100` keeps NOSave off port 8000, which Colibri uses.
- You do not need a database setting. NOSave creates its SQLite file at `backend\data\nosave.db`.
- Changing the embedding model later means re-uploading your documents.

## 4. Start NOSave
Double-click `D:\NoSave\start.bat`. First run takes a few minutes: it creates `.venv`, installs dependencies, builds the UI if Node.js is installed, and opens http://127.0.0.1:8100.

Later runs start straight away. Start Colibri first so the first answer doesn't wait for the fallback.

## 5. Check that everything is connected
Open http://127.0.0.1:8100/health and look for:
- `database.status`: `connected`
- `llm.colibri.status`: `connected` (if `unreachable`, Colibri isn't running or the URL in `.env` is wrong)
- `llm.ollama.status`: `connected`, with `required_models_present` all `true`
- `web_search.providers`: includes `duckduckgo` (and `tavily` once you add a key)

## 6. Use it
1. **Upload documents** in the Knowledge Vault (PDF, DOCX, PPTX, TXT, MD, HTML, XLSX, CSV). Wait for status `indexed`.
2. **Ask questions** in the chat. The badge shows `Grounded RAG` when your documents were used, and the sender shows `Colibri (Local)` or `Ollama (Local)`.
3. **Web toggle** (composer): turn it on for current or external facts. Only a PII-scrubbed query leaves your machine, and the badge shows the provider and whether anything was removed.
4. **Temporary chat** keeps everything in memory only and never uses the web.

## 7. Optional: better web search with Tavily
1. Create a key at https://tavily.com.
2. Put it in `backend\.env` as `TAVILY_API_KEY=your-key`. Don't share or commit this file.
3. Restart NOSave. `/health` should now list `tavily` first.

Without a key, DuckDuckGo is used and works but can be rate-limited.

## 8. Troubleshooting
| Symptom | Fix |
|---|---|
| Badge says Ollama (Local) | Colibri is down, slow to answer, or in its 30 s cooldown. Check step 1 and `/health`. |
| First answer is slow | Colibri loads the model on first use. Raise `COLIBRI_READ_TIMEOUT` if it falls back too early. |
| Documents are ignored, answer is "general knowledge" | Ask with words that appear in the document, or pick the document in the dropdown. |
| Port already in use | Another program has 8100. Change `PORT` in `.env`. |
| Upload fails with embedding error | `ollama pull nomic-embed-text` and make sure Ollama is running. |
| Web: blocked (private data) | Your message contained a card number, key, SSN or similar. This is intentional; remove it. |

## 9. Daily routine
1. Start Colibri (`START-HERE.bat` in its folder).
2. Start NOSave (`start.bat`).
3. When done, close both windows (`c\coli.cmd stop` for Colibri).

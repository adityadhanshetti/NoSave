# NOSave setup (Windows)

1. Install Python 3.10+ (tick "Add Python to PATH") and, once, Node.js LTS. Install Ollama from https://ollama.com/download if you don't have it.
2. Double-click `start.bat`. First run creates the private Python environment and builds the UI (a few minutes), then opens the app.
3. The app shows a **setup screen**: it reads your RAM and CPU, picks small AI models that fit your laptop, and shows their size.
   Press **Download** to confirm. A progress bar shows the download. When it finishes the app opens by itself.
4. Upload documents under **Documents**, then ask questions in **Chat**. Use the Web button for current facts (only a scrubbed search query leaves your computer).

Later runs: just double-click `start.bat`.

Tips
- Models are chosen by RAM: under 8 GB = light, 8-15 GB = standard, 15-30 GB = performance, 30 GB+ = workstation. Override with `PROFILE=` or `OLLAMA_CHAT_MODEL=` in `backend\.env`.
- Colibri is switched off by default. To try it later set `COLIBRI_ENABLED=true` and `COLIBRI_BASE_URL` in `backend\.env`.
- Optional: add `TAVILY_API_KEY=` to `backend\.env` for better web search.
- Port busy? Change `PORT` in `backend\.env`.

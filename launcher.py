#!/usr/bin/env python3
"""NOSave one-click launcher (Windows / macOS / Linux). Run:  python launcher.py

First run sets everything up; later runs just start the app:
  1. creates a private virtualenv and installs backend dependencies
  2. installs Ollama if missing (winget / brew; prints instructions on Linux)
  3. detects your RAM and pulls the right small models for your laptop (CPU-only is fine)
  4. builds the web UI once (if Node.js is available) so a single server serves everything
  5. starts the server and opens http://127.0.0.1:8000

Flags: --no-browser   --skip-models   --reinstall
"""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
VENV = ROOT / ".venv"
IS_WIN = platform.system() == "Windows"
PY = VENV / ("Scripts/python.exe" if IS_WIN else "bin/python")
OLLAMA_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")


def _env_file_value(key: str, default: str) -> str:
    """PORT may also be set in backend/.env (the process environment wins)."""
    try:
        for line in (BACKEND / ".env").read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(key + "="):
                return line.split("=", 1)[1].split("#", 1)[0].strip() or default
    except OSError:
        pass
    return default


PORT = int(os.environ.get("PORT") or _env_file_value("PORT", "8000"))


def say(msg: str) -> None:
    print(f"\n==> {msg}", flush=True)


def run(cmd, **kw) -> int:
    return subprocess.call([str(c) for c in cmd], **kw)


# ---------------------------------------------------------------- python env
def ensure_venv(reinstall: bool) -> None:
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10+ is required. Install it from https://www.python.org/downloads/")
    req = BACKEND / "requirements.txt"
    stamp = VENV / ".req-hash"
    digest = hashlib.sha256(req.read_bytes()).hexdigest()
    if not PY.exists():
        say("Creating virtual environment (.venv)")
        if run([sys.executable, "-m", "venv", VENV]) != 0:
            sys.exit("Could not create a virtual environment.")
    if reinstall or not stamp.exists() or stamp.read_text() != digest:
        say("Installing backend dependencies (first run can take a few minutes)")
        if run([PY, "-m", "pip", "install", "--upgrade", "pip"]) != 0:
            sys.exit("pip upgrade failed.")
        if run([PY, "-m", "pip", "install", "-r", req]) != 0:
            sys.exit("Dependency installation failed. Check your internet connection and retry.")
        say("Downloading small language-data files for the search engine (one time)")
        run([PY, "-c",
             "import nltk;[nltk.download(p, quiet=True) for p in "
             "('stopwords','punkt','punkt_tab','wordnet','omw-1.4')]"])
        stamp.write_text(digest)


# -------------------------------------------------------------------- ollama
def find_ollama() -> str | None:
    exe = shutil.which("ollama")
    if exe:
        return exe
    candidates = []
    if IS_WIN:
        local = os.environ.get("LOCALAPPDATA", "")
        candidates.append(Path(local) / "Programs" / "Ollama" / "ollama.exe")
    elif platform.system() == "Darwin":
        candidates += [Path("/usr/local/bin/ollama"), Path("/opt/homebrew/bin/ollama"),
                       Path("/Applications/Ollama.app/Contents/Resources/ollama")]
    return next((str(c) for c in candidates if c.exists()), None)


def ensure_ollama() -> str:
    exe = find_ollama()
    if exe:
        return exe
    say("Ollama (the local AI engine) is not installed")
    if IS_WIN and shutil.which("winget"):
        run(["winget", "install", "-e", "--id", "Ollama.Ollama",
             "--accept-package-agreements", "--accept-source-agreements"])
    elif platform.system() == "Darwin" and shutil.which("brew"):
        run(["brew", "install", "ollama"])
    exe = find_ollama()
    if not exe:
        sys.exit(
            "Please install Ollama from https://ollama.com/download "
            "(Linux: curl -fsSL https://ollama.com/install.sh | sh), then run this launcher again."
        )
    return exe


def ollama_up() -> bool:
    try:
        urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=2)
        return True
    except Exception:
        return False


def ensure_ollama_running(exe: str) -> None:
    if ollama_up():
        return
    say("Starting Ollama")
    kw = {"creationflags": 0x08000000} if IS_WIN else {}  # CREATE_NO_WINDOW
    subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    for _ in range(40):
        if ollama_up():
            return
        time.sleep(0.5)
    sys.exit("Ollama did not start. Open the Ollama app manually and retry.")


def installed_models() -> set[str]:
    with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5) as r:
        return {m["name"] for m in json.load(r).get("models", [])}


def ensure_models(exe: str) -> None:
    out = subprocess.check_output(
        [str(PY), "-c", "import json;from app.core.hardware import describe;print(json.dumps(describe()))"],
        cwd=BACKEND, text=True)
    info = json.loads(out.strip().splitlines()[-1])
    prof, hw = info["profile"], info["hardware"]
    say(f"Detected {hw.get('ram_gb', '?')} GB RAM, {hw['cpu_threads']} CPU threads "
        f"-> profile '{prof['name']}' ({prof['chat_model']} + {prof['embed_model']})")
    have = installed_models()
    for model in (prof["embed_model"], prof["chat_model"]):
        if not any(h == model or h.startswith(model + ":") or h.split(":")[0] == model for h in have):
            say(f"Downloading model {model} (one time)")
            if run([exe, "pull", model]) != 0:
                sys.exit(f"Could not download {model}. Check your internet connection and retry.")


# ------------------------------------------------------------------ frontend
def ensure_frontend() -> None:
    if (FRONTEND / "dist" / "index.html").exists():
        return
    npm = shutil.which("npm")
    if not npm:
        print("\n[!] The web UI is not built and Node.js was not found. Install Node.js LTS "
              "(https://nodejs.org) and run again, or download a release that includes frontend/dist.")
        return
    say("Building the web UI (one time)")
    if run([npm, "install"], cwd=FRONTEND) == 0:
        run([npm, "run", "build"], cwd=FRONTEND)


# ---------------------------------------------------------------------- main
def main() -> None:
    args = set(sys.argv[1:])
    ensure_venv("--reinstall" in args)
    exe = ensure_ollama()
    ensure_ollama_running(exe)
    if "--skip-models" not in args:
        ensure_models(exe)
    ensure_frontend()

    url = f"http://127.0.0.1:{PORT}"
    say(f"NOSave is starting at {url}  (Ctrl+C to stop)")
    if "--no-browser" not in args:
        import threading
        threading.Timer(3.0, lambda: webbrowser.open(url)).start()
    try:
        run([PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", PORT], cwd=BACKEND)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

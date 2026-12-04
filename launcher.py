#!/usr/bin/env python3
"""NOSave one-click launcher (Windows / macOS / Linux). Run:  python launcher.py

First run sets everything up; later runs just start the app:
  1. creates a private virtualenv and installs backend dependencies
  2. builds the web UI once (if Node.js is available) so a single server serves everything
  3. starts the server and opens it in your browser

Models are NOT downloaded here. The app's setup screen detects your device, shows what it needs
(AI engine + the right-sized models for your RAM) and downloads it after you press "Download".

Flags: --no-browser   --reinstall
"""
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
VENV = ROOT / ".venv"
IS_WIN = platform.system() == "Windows"
PY = VENV / ("Scripts/python.exe" if IS_WIN else "bin/python")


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

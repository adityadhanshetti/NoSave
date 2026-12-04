"""First-run setup: detect the device, show what has to be downloaded, and download it once the user confirms.

The launcher only prepares Python and the UI. Everything that needs a big download (the local AI engine's
models) is driven from the browser through these endpoints so the user stays in control:

  GET  /api/setup/status   what this device needs, what is already installed, current download progress
  POST /api/setup/start    start (or resume) downloading the missing models after the user confirmed
"""
import asyncio
import json
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import structlog
from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.core.hardware import describe
from app.providers.ollama_provider import ollama_provider

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/setup", tags=["Setup"])

# Approximate download sizes (GB) shown to the user before they confirm.
MODEL_SIZE_GB = {"nomic-embed-text": 0.3, "qwen3:1.7b": 1.4, "qwen3:4b": 2.6, "qwen3:8b": 5.2}
DEFAULT_SIZE_GB = 3.0

_job: Dict[str, Any] = {"state": "idle", "current": None, "percent": 0, "detail": "", "error": None}
_task: Optional["asyncio.Task"] = None


def find_ollama() -> Optional[str]:
    exe = shutil.which("ollama")
    if exe:
        return exe
    candidates: List[Path] = []
    if platform.system() == "Windows":
        candidates.append(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe")
    elif platform.system() == "Darwin":
        candidates += [Path("/usr/local/bin/ollama"), Path("/opt/homebrew/bin/ollama"),
                       Path("/Applications/Ollama.app/Contents/Resources/ollama")]
    return next((str(c) for c in candidates if c.exists()), None)


async def _installed_models() -> Optional[List[str]]:
    """Model names known to Ollama, or None when Ollama is not reachable."""
    try:
        async with ollama_provider._client(timeout=3.0) as c:
            r = await c.get(f"{ollama_provider.base_url}/api/tags")
        r.raise_for_status()
        return [m.get("name", "") for m in r.json().get("models", [])]
    except Exception:
        return None


def _has(model: str, installed: List[str]) -> bool:
    base = model.split(":")[0]
    return any(n == model or (":" not in model and n == f"{model}:latest") or
               (":" not in model and n.split(":")[0] == base) for n in installed)


def _required() -> List[Dict[str, Any]]:
    return [
        {"name": settings.OLLAMA_EMBED_MODEL, "role": "Document search (embeddings)"},
        {"name": settings.OLLAMA_CHAT_MODEL, "role": "Answers (language model)"},
    ]


def _free_disk_gb() -> Optional[float]:
    try:
        Path("data").mkdir(exist_ok=True)
        return round(shutil.disk_usage("data").free / 1024**3, 1)
    except Exception:
        return None


@router.get("/status")
async def setup_status() -> Dict[str, Any]:
    info = describe()
    installed = await _installed_models()
    models = []
    for m in _required():
        models.append({**m, "size_gb": MODEL_SIZE_GB.get(m["name"], DEFAULT_SIZE_GB),
                       "installed": bool(installed is not None and _has(m["name"], installed))})
    missing = [m for m in models if not m["installed"]]
    return {
        "ready": installed is not None and not missing,
        "ollama": {"installed": bool(find_ollama()) or installed is not None, "running": installed is not None},
        "hardware": info["hardware"],
        "profile": info["profile"],
        "models": models,
        "download_gb": round(sum(m["size_gb"] for m in missing), 1),
        "free_disk_gb": _free_disk_gb(),
        "download": dict(_job),
    }


async def _start_ollama(exe: str) -> bool:
    kw = {"creationflags": 0x08000000} if platform.system() == "Windows" else {}  # CREATE_NO_WINDOW
    subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    for _ in range(40):
        if await _installed_models() is not None:
            return True
        await asyncio.sleep(0.5)
    return False


async def _pull(name: str, base_pct: float, span_pct: float) -> None:
    async with ollama_provider._client(timeout=None) as c:
        async with c.stream("POST", f"{ollama_provider.base_url}/api/pull", json={"name": name, "stream": True}) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"Ollama refused to download {name} (HTTP {r.status_code}).")
            async for line in r.aiter_lines():
                if not line:
                    continue
                d = json.loads(line)
                if d.get("error"):
                    raise RuntimeError(d["error"])
                total, done = d.get("total"), d.get("completed")
                _job["detail"] = d.get("status", "")
                if total:
                    _job["percent"] = round(base_pct + span_pct * (done or 0) / total, 1)


async def _run_download(missing: List[Dict[str, Any]]) -> None:
    try:
        weights = [m["size_gb"] for m in missing]
        total = sum(weights) or 1.0
        base = 0.0
        for m, w in zip(missing, weights):
            span = 100.0 * w / total
            _job.update(current=m["name"], detail="Starting…")
            await _pull(m["name"], base, span)
            base += span
            _job["percent"] = round(base, 1)
        _job.update(state="done", current=None, percent=100, detail="All set")
    except Exception as e:
        logger.error("Model download failed", error=str(e))
        _job.update(state="error", error=f"{type(e).__name__}: {e}".rstrip(": "))


@router.post("/start")
async def start_setup() -> Dict[str, Any]:
    """Called after the user pressed 'Download' in the setup screen."""
    global _task
    if _job["state"] == "running":
        return {"started": False, "already_running": True}

    installed = await _installed_models()
    if installed is None:
        exe = find_ollama()
        if not exe:
            raise HTTPException(409, "Ollama is not installed. Install it from https://ollama.com/download "
                                     "and press 'Check again'.")
        if not await _start_ollama(exe):
            raise HTTPException(409, "Ollama is installed but did not start. Open the Ollama app and retry.")
        installed = await _installed_models() or []

    missing = [{**m, "size_gb": MODEL_SIZE_GB.get(m["name"], DEFAULT_SIZE_GB)}
               for m in _required() if not _has(m["name"], installed)]
    if not missing:
        _job.update(state="done", current=None, percent=100, detail="All set", error=None)
        return {"started": False, "ready": True}

    _job.update(state="running", current=missing[0]["name"], percent=0, detail="Starting…", error=None)
    _task = asyncio.create_task(_run_download(missing))
    return {"started": True, "models": [m["name"] for m in missing]}

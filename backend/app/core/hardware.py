"""Hardware detection and model-profile selection so NOSave runs on any laptop (CPU-only is fine)."""
import os
import platform
from dataclasses import dataclass, asdict
from typing import Any, Dict, Optional

try:
    import psutil  # type: ignore
except Exception:  # psutil is optional; fall back to conservative defaults
    psutil = None


@dataclass(frozen=True)
class Profile:
    name: str
    chat_model: str
    embed_model: str
    context_window: int
    top_k: int


# Chosen so the *smallest* tier runs on an 8 GB, GPU-less laptop alongside the OS and browser.
PROFILES = {
    "light": Profile("light", "qwen3:1.7b", "nomic-embed-text", 4096, 5),
    "standard": Profile("standard", "qwen3:4b", "nomic-embed-text", 8192, 8),
    "performance": Profile("performance", "qwen3:4b", "nomic-embed-text", 16384, 10),
    "workstation": Profile("workstation", "qwen3:8b", "nomic-embed-text", 16384, 10),
}


def detect_hardware() -> Dict[str, Any]:
    ram_gb: Optional[float] = None
    avail_gb: Optional[float] = None
    if psutil:
        vm = psutil.virtual_memory()
        ram_gb = round(vm.total / 1024**3, 1)
        avail_gb = round(vm.available / 1024**3, 1)
    return {
        "os": platform.system(),
        "machine": platform.machine(),
        "cpu_threads": os.cpu_count() or 1,
        "ram_gb": ram_gb,
        "available_ram_gb": avail_gb,
    }


def select_profile(hw: Optional[Dict[str, Any]] = None, force: Optional[str] = None) -> Profile:
    """force (settings.PROFILE) overrides detection. Unknown RAM -> 'light' (safest)."""
    if force and force.lower() in PROFILES:
        return PROFILES[force.lower()]
    hw = hw or detect_hardware()
    ram = hw.get("ram_gb")
    if ram is None or ram < 7.5:
        return PROFILES["light"]
    if ram < 15:
        return PROFILES["standard"] if ram >= 11 else PROFILES["light"]
    if ram < 30:
        return PROFILES["performance"]
    return PROFILES["workstation"]


def describe() -> Dict[str, Any]:
    hw = detect_hardware()
    return {"hardware": hw, "profile": asdict(select_profile(hw))}

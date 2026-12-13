from __future__ import annotations

import os
import socket
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def detect_lan_ip() -> str:
    """Detect primary LAN Wi-Fi/Ethernet IPv4 address without sending packets."""
    override = os.getenv("LAN_IP", "").strip()
    if override:
        return override
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
    except OSError:
        ip = "127.0.0.1"
    finally:
        sock.close()
    return ip


def _resolve_gemini_api_key() -> str:
    k1 = os.getenv("GEMINI_API_KEY", "").strip()
    k2 = os.getenv("GEMINI_API_KEY2", "").strip()
    if k1 == "your_gemini_api_key_here":
        k1 = ""
    if k2 == "your_gemini_api_key_here":
        k2 = ""
    # Prefer standard AI Studio API key when k1 is empty or an oversized stand-in token
    if k2 and (not k1 or (len(k1) > 120 and len(k2) <= 120)):
        return k2
    return k1 or k2


@dataclass
class Settings:
    project_root: Path = PROJECT_ROOT
    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data")
    campaigns_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "campaigns")
    media_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "media")
    certs_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "certs")
    frontend_dist_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "frontend" / "dist")

    host: str = field(default_factory=lambda: os.getenv("HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(os.getenv("PORT", "8443")))
    use_https: bool = field(
        default_factory=lambda: os.getenv("USE_HTTPS", "true").lower() in ("1", "true", "yes")
    )
    public_base_url: str = field(default_factory=lambda: os.getenv("PUBLIC_BASE_URL", "").strip())

    gemini_api_key: str = field(default_factory=_resolve_gemini_api_key)
    live_model: str = field(default_factory=lambda: os.getenv("GEMINI_LIVE_MODEL", "gemini-4-live"))
    affective_live_model: str = field(
        default_factory=lambda: os.getenv(
            "GEMINI_AFFECTIVE_LIVE_MODEL", "gemini-2.5-flash-native-audio-latest"
        )
    )
    director_fast_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_DIRECTOR_MODEL", "gemini-4-hydrogen")
    )
    image_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_IMAGE_MODEL", "gemini-nano-banana-3")
    )
    demo_mode: bool = field(
        default_factory=lambda: os.getenv("DEMO_MODE", "auto").lower() in ("1", "true", "yes")
    )
    demo_fallback_enabled: bool = field(
        default_factory=lambda: os.getenv("DEMO_MODE", "auto").lower() != "off"
    )
    live_reconnect_seconds: int = field(
        default_factory=lambda: int(os.getenv("LIVE_RECONNECT_SECONDS", "540"))  # 9 minutes
    )

    def ensure_dirs(self) -> None:
        for directory in (self.data_dir, self.campaigns_dir, self.media_dir, self.certs_dir):
            directory.mkdir(parents=True, exist_ok=True)

    def join_url(self, request_origin: str | None = None) -> str:
        if self.public_base_url:
            return f"{self.public_base_url.rstrip('/')}/play"
        lan_ip = detect_lan_ip()
        if request_origin and ("localhost" not in request_origin and "127.0.0.1" not in request_origin):
            return f"{request_origin.rstrip('/')}/play"
        scheme = "https" if self.use_https else "http"
        return f"{scheme}://{lan_ip}:{self.port}/play"


settings = Settings()
settings.ensure_dirs()

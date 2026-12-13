#!/usr/bin/env python3
"""Generate local LAN self-signed HTTPS certificates for Infinite Dungeon TV."""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.certs import ensure_https_certificates  # noqa: E402
from app.config import detect_lan_ip, settings  # noqa: E402


def main() -> None:
    cert_path, key_path, ca_path = ensure_https_certificates(settings.certs_dir)
    lan_ip = detect_lan_ip()
    print("=== Infinite Dungeon TV: Local HTTPS Ready ===")
    print(f"Detected LAN IP : {lan_ip}")
    print(f"Server Cert     : {cert_path}")
    print(f"Server Key      : {key_path}")
    print(f"Local Root CA   : {ca_path}")
    print(f"Table TV URL    : https://{lan_ip}:{settings.port}/table")
    print(f"Mobile Play URL : https://{lan_ip}:{settings.port}/play")


if __name__ == "__main__":
    main()

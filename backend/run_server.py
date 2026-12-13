#!/usr/bin/env python3
from __future__ import annotations

import uvicorn

from app.certs import ensure_https_certificates
from app.config import detect_lan_ip, settings


def main() -> None:
    kwargs: dict = {
        "host": settings.host,
        "port": settings.port,
        "log_level": "info",
    }
    scheme = "http"
    if settings.use_https:
        cert_path, key_path, ca_path = ensure_https_certificates(settings.certs_dir)
        kwargs["ssl_certfile"] = str(cert_path)
        kwargs["ssl_keyfile"] = str(key_path)
        scheme = "https"
        print(f"[HTTPS] Local Root CA : {ca_path}")

    lan_ip = detect_lan_ip()
    print("============================================================")
    print("  INFINITE DUNGEON TV — AI Game Master (ПЧК Edition)")
    print(f"  TV / PC Screen : {scheme}://{lan_ip}:{settings.port}/table")
    print(f"  Mobile Remote  : {scheme}://{lan_ip}:{settings.port}/play")
    print("============================================================")
    uvicorn.run("app.main:app", **kwargs)


if __name__ == "__main__":
    main()

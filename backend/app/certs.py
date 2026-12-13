from __future__ import annotations

import datetime as dt
import ipaddress
import shutil
import subprocess
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from .config import detect_lan_ip


def ensure_https_certificates(certs_dir: Path, extra_ips: list[str] | None = None) -> tuple[Path, Path, Path]:
    """
    Ensure self-signed LAN HTTPS certificates exist so iOS/Android browsers allow
    getUserMedia() (microphone & selfie camera) over local Wi-Fi IPs.

    Uses `mkcert` automatically if installed on the host PC; otherwise generates a
    local Root CA + SAN server certificate using `cryptography`.
    """
    certs_dir.mkdir(parents=True, exist_ok=True)
    ca_cert_path = certs_dir / "dungeon-ca.pem"
    ca_key_path = certs_dir / "dungeon-ca-key.pem"
    cert_path = certs_dir / "server-cert.pem"
    key_path = certs_dir / "server-key.pem"
    ip_stamp_path = certs_dir / "active_lan_ip.txt"

    lan_ip = detect_lan_ip()
    candidate_ips = {"127.0.0.1", lan_ip}
    if extra_ips:
        candidate_ips.update(ip for ip in extra_ips if ip)

    stamp_value = ",".join(sorted(candidate_ips))
    if (
        cert_path.exists()
        and key_path.exists()
        and ip_stamp_path.exists()
        and ip_stamp_path.read_text(encoding="utf-8").strip() == stamp_value
    ):
        return cert_path, key_path, ca_cert_path

    mkcert_bin = shutil.which("mkcert")
    if mkcert_bin:
        cmd = [
            mkcert_bin,
            "-cert-file",
            str(cert_path),
            "-key-file",
            str(key_path),
            "localhost",
            *sorted(candidate_ips),
        ]
        result = subprocess.run(cmd, check=False, capture_output=True, text=True)
        if result.returncode == 0 and cert_path.exists() and key_path.exists():
            ip_stamp_path.write_text(stamp_value, encoding="utf-8")
            return cert_path, key_path, ca_cert_path

    now = dt.datetime.now(dt.timezone.utc)

    # Load or create Root CA so phones only need to trust it once if desired
    if ca_cert_path.exists() and ca_key_path.exists():
        ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
        ca_cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
    else:
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        ca_subject = x509.Name(
            [
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Infinite Dungeon TV Local CA"),
                x509.NameAttribute(NameOID.COMMON_NAME, "Infinite Dungeon TV Root CA"),
            ]
        )
        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(ca_subject)
            .issuer_name(ca_subject)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(ca_key, hashes.SHA256())
        )
        ca_key_path.write_bytes(
            ca_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        ca_cert_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))

    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Infinite Dungeon TV"),
            x509.NameAttribute(NameOID.COMMON_NAME, lan_ip),
        ]
    )

    san_entries: list[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.DNSName("infinite-dungeon.local"),
    ]
    for raw_ip in sorted(candidate_ips):
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(raw_ip)))
        except ValueError:
            san_entries.append(x509.DNSName(raw_ip))

    server_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=825))  # iOS max validity <= 825 days
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )

    key_path.write_bytes(
        server_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(server_cert.public_bytes(serialization.Encoding.PEM))
    ip_stamp_path.write_text(stamp_value, encoding="utf-8")
    return cert_path, key_path, ca_cert_path

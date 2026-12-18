"""Frozen-app entry point (PyInstaller): same as `python -m app`."""

import sys


def _check_imports() -> int:
    """Build check: the macOS-only modules Analyze Screen needs are in the bundle."""
    import Foundation  # noqa: F401
    import Quartz  # noqa: F401
    import Vision  # noqa: F401

    # Analyze Screen relies on these to detect and request Screen Recording access.
    for name in ("CGPreflightScreenCaptureAccess", "CGRequestScreenCaptureAccess"):
        if not hasattr(Quartz, name):
            print(f"missing Quartz.{name}")
            return 1
    print("macOS imports ok: Vision, Quartz (screen access checks), Foundation")
    return 0


def _check_tls(online: bool) -> int:
    """Build check: the bundle can verify TLS certificates (Deepgram live WebSocket)."""
    import socket

    from app.stt.live import tls_context

    ctx = tls_context()
    cas = ctx.cert_store_stats()["x509_ca"]
    assert cas > 50, f"only {cas} CA certificates loaded"
    print(f"TLS ok: {cas} CA certificates")
    if online:
        with socket.create_connection(("api.deepgram.com", 443), timeout=10) as raw:
            with ctx.wrap_socket(raw, server_hostname="api.deepgram.com") as tls:
                print(f"TLS handshake with api.deepgram.com ok ({tls.version()})")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-imports"]:
        raise SystemExit(_check_imports())
    if sys.argv[1:2] == ["--check-tls"]:
        raise SystemExit(_check_tls(online="--offline" not in sys.argv))
    from app.__main__ import main

    raise SystemExit(main())

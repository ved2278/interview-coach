"""Frozen-app entry point (PyInstaller): same as `python -m app`."""

import sys


def _check_imports() -> int:
    """Build check: the macOS-only modules Analyze Screen needs are in the bundle."""
    import Foundation  # noqa: F401
    import Quartz  # noqa: F401
    import Vision  # noqa: F401

    print("macOS imports ok: Vision, Quartz, Foundation")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-imports"]:
        raise SystemExit(_check_imports())
    from app.__main__ import main

    raise SystemExit(main())

# PyInstaller spec for the bundled backend (one folder, fast start on older Macs).
# Build with scripts/build-backend.sh; output: backend/dist/interview-coach-backend/
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve().parent  # backend/

hidden = (
    collect_submodules("app")
    + collect_submodules("uvicorn")
    + collect_submodules("keyring.backends")
    + ["websockets.legacy", "websockets.asyncio"]
)
datas = [(str(ROOT / "app" / "knowledge" / "questions"), "app/knowledge/questions")]
# keyring finds the macOS Keychain backend through package metadata (entry points).
datas += copy_metadata("keyring")
if sys.platform == "darwin":
    hidden += ["Vision", "Quartz", "Foundation", "objc"]

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "pytest", "ruff", "pywhispercpp", "IPython", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="interview-coach-backend",
    console=True,
    strip=False,
    upx=False,
    target_arch=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="interview-coach-backend")

# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules


root = Path(SPECPATH).parent
sample_root = root / "sample-project"
sample_datas = []
for source in sample_root.rglob("*"):
    if not source.is_file():
        continue
    relative = source.relative_to(sample_root)
    if "exports" in relative.parts or source.name.endswith((".db-wal", ".db-shm")):
        continue
    sample_datas.append((str(source), str(Path("sample-project") / relative.parent)))
datas = [
    (str(root / "frontend" / "dist"), "frontend/dist"),
    (str(root / "frontend" / "public" / "assets"), "frontend/public/assets"),
    (str(root / "backend" / "migrations"), "backend/migrations"),
    (str(root / "backend" / "alembic.ini"), "backend"),
    (str(root / "backend" / "app" / "playthrough_engine.mjs"), "backend/app"),
    (str(root / "backend" / "app" / "playthrough_runner.mjs"), "backend/app"),
] + sample_datas
hiddenimports = collect_submodules("uvicorn") + collect_submodules("webview")

a = Analysis(
    [str(root / "backend" / "desktop.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "cefpython3", "gi", "kivy", "PyQt5", "PyQt6", "PySide2", "PySide6"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ArcADVtools",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=str(root / "packaging" / "app.ico"),
)
# Console bridge for MCP clients that launch a local command (stdio). Standard library only.
mcp_analysis = Analysis(
    [str(root / "backend" / "mcp_stdio.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "tkinter"],
    noarchive=False,
    optimize=0,
)
mcp_pyz = PYZ(mcp_analysis.pure)
mcp_exe = EXE(
    mcp_pyz,
    mcp_analysis.scripts,
    [],
    exclude_binaries=True,
    name="ArcADVtools-mcp",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    icon=str(root / "packaging" / "app.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    mcp_exe,
    mcp_analysis.binaries,
    mcp_analysis.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="ArcADVtools",
)

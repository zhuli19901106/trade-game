# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Trade Game local backend.

Build from the repository root:
  npm run build:backend

The output is a self-contained onedir executable (no Python installation or
uv/Node required on the target machine). Source files are compiled into the
executable/PYZ and are not shipped as loose .py files.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

spec_dir = Path(SPECPATH).resolve()
backend_root = spec_dir.parent
repo_root = backend_root.parent

# Only compiled artifacts and runtime data are shipped. Python/Cython/C source
# files pulled in as package "data" by collect_all must not appear on disk.
SOURCE_SUFFIXES = {
    ".py",
    ".pyw",
    ".pyx",
    ".pxd",
    ".pxi",
    ".c",
    ".cc",
    ".cpp",
    ".h",
    ".hpp",
}

datas = [
    (
        str(backend_root / "tradegame_backend" / "data"),
        "tradegame_backend/data",
    ),
    (
        str(backend_root / "tradegame_backend" / "ai" / "builtin_skills"),
        "tradegame_backend/ai/builtin_skills",
    ),
    (
        str(backend_root / "tradegame_backend" / "ai" / "glossary_index.json"),
        "tradegame_backend/ai",
    ),
]
binaries = []
hiddenimports = []

for package in ("akshare", "baostock", "uvicorn"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    for src, dest in pkg_datas:
        if Path(src).suffix.lower() not in SOURCE_SUFFIXES:
            datas.append((src, dest))
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

hiddenimports += collect_submodules("tradegame_backend")

a = Analysis(
    [str(backend_root / "packaging" / "entrypoint.py")],
    pathex=[str(backend_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

a.datas = [item for item in a.datas if Path(item[0]).suffix.lower() not in SOURCE_SUFFIXES]
a.binaries = [
    item for item in a.binaries if Path(item[0]).suffix.lower() not in SOURCE_SUFFIXES
]

pyz = PYZ(a.pure)

icon_path = repo_root / "build" / "icon.ico"
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="tradegame-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon=str(icon_path) if icon_path.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="tradegame-backend",
)

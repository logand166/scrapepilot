# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the standalone ScrapePilot desktop app (single .exe, no console)."""

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
PACKAGING = ROOT / "packaging"

datas = []
binaries = []
hiddenimports = [
    "sqlite3",
    "psycopg",
    "psycopg_binary",
    "pymysql",
    "keyring.backends.Windows",
]

# Playwright ships the Node driver and browser protocol files as package data.
for package in ("playwright",):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

# Dialect modules are imported dynamically by SQLAlchemy from URL driver names.
hiddenimports += collect_submodules("sqlalchemy.dialects")
hiddenimports += collect_submodules("pymysql")
hiddenimports += collect_submodules("psycopg")

# Keyring discovers backends through package metadata / entry points.
datas += copy_metadata("keyring")
datas += collect_data_files("keyring")

# ScrapePilot's injected analyzer script is read from disk at runtime.
datas.append((str(SRC / "scrapepilot" / "engine" / "dom_analyzer.js"), "scrapepilot/engine"))

a = Analysis(
    [str(PACKAGING / "launcher.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "IPython", "pytest"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ScrapePilot",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(PACKAGING, "scrapepilot.ico"),
    version=os.path.join(PACKAGING, "version_info.txt"),
)

# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-folder spec for the native ``ch`` executable.

Build from an environment that has both internal distributions installed (the
core wheel and ``change-harness-control-plane[server]``) plus PyInstaller:

    python -m PyInstaller --noconfirm --clean \
      --distpath dist/native --workpath build/native \
      deploy/native/change-harness.spec

The result is ``dist/native/change-harness/`` with ``ch`` (``ch.exe`` on
Windows) and its ``_internal`` runtime. One-folder is deliberate: a one-file
build unpacks a temporary runtime on every start, which breaks the server
lifecycle and antivirus expectations. ``tools/build_native.py`` wraps this spec
for CI and packages.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
NAME = "change-harness"

# Reference data the CLI reads by path: policies and profiles for
# classification, schemas for validation, scripts for `ch onboard`/`doctor`,
# and the root templates `ch bootstrap` copies. The Dockerfile copies the same
# directories for the same reason; keep the two lists in step.
DATA_DIRECTORIES = ("policies", "profiles", "spec", "scripts", "root")

datas = [(str(ROOT / name), name) for name in DATA_DIRECTORIES]
# Package data inside change_harness (py.typed and ui/assets) and anything the
# service ships. collect_data_files keeps the destination relative to the
# package, so frozen paths match a normal install.
datas += collect_data_files("change_harness")
datas += collect_data_files("control_plane")

# `ch server` imports control_plane lazily, so static analysis alone would miss
# the whole service. collect_submodules also captures the host adapters. Uvicorn
# resolves its loop/protocol implementations by name at run time.
hiddenimports = sorted(
    set(
        collect_submodules("control_plane")
        + collect_submodules("uvicorn")
        + [
            "uvicorn.logging",
            "uvicorn.loops.auto",
            "uvicorn.loops.asyncio",
            "uvicorn.protocols.http.auto",
            "uvicorn.protocols.http.h11_impl",
            "uvicorn.lifespan.on",
            "uvicorn.lifespan.off",
        ]
    )
)

# Tests, developer tooling, and build front ends are not runtime dependencies.
# Excluding them keeps the payload small and keeps test fixtures out of the
# shipped artifact.
EXCLUDES = [
    "distutils",
    "mypy",
    "pip",
    "pytest",
    "ruff",
    "setuptools",
    "tests",
    "unittest",
]

a = Analysis(
    [str(ROOT / "deploy" / "native" / "ch_entry.py")],
    pathex=[str(ROOT / "src"), str(ROOT / "services" / "control-plane")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ch",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=NAME,
)

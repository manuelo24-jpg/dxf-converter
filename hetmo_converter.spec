# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import shutil

from PyInstaller.utils.hooks import collect_all, copy_metadata

ROOT = Path(SPECPATH).resolve()

datas: list[tuple[str, str]] = [
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    (str(ROOT / "assets"), "assets"),
]
binaries: list[tuple[str, str]] = []
hiddenimports: list[str] = []

for pkg in ("webview", "pythonnet", "clr_loader", "ezdxf"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

datas += copy_metadata("ezdxf")

block_cipher = None

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="HetmoConversorCAD",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "hetmo-icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="HetmoConversorCAD",
)

# Copiar config/profiles/ (editable) y dwgconv/ junto al .exe (sin duplicar en _internal/)
dist_app_dir = Path(DISTPATH) / "HetmoConversorCAD"

profiles_src = ROOT / "config" / "profiles"
profiles_dst = dist_app_dir / "config" / "profiles"
if profiles_dst.exists():
    shutil.rmtree(profiles_dst)
if profiles_src.is_dir():
    shutil.copytree(profiles_src, profiles_dst)

dwgconv_src = ROOT / "build_staging" / "dwgconv"
dwgconv_dst = dist_app_dir / "dwgconv"
if dwgconv_dst.exists():
    shutil.rmtree(dwgconv_dst)
if dwgconv_src.is_dir():
    shutil.copytree(dwgconv_src, dwgconv_dst)

# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir build: console CLI and windowed GUI sharing one _internal."""

from pathlib import Path

repo_root = Path(SPECPATH).resolve().parent
packaging_dir = repo_root / "packaging"
icon_path = repo_root / "build" / "hd2bluecoin.ico"
icon_arg = str(icon_path) if icon_path.is_file() else None

cli_analysis = Analysis(
    [str(packaging_dir / "cli_entry.py")],
    pathex=[str(repo_root)],
    binaries=[],
    datas=[],
    hiddenimports=["hd2bluecoin._privileged"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
    optimize=1,
)

gui_datas = []
if icon_path.is_file():
    gui_datas.append((str(icon_path), "."))
gui_analysis = Analysis(
    [str(packaging_dir / "gui_entry.py")],
    pathex=[str(repo_root)],
    binaries=[],
    datas=gui_datas,
    hiddenimports=[
        "hd2bluecoin.gui",
        "hd2bluecoin._privileged",
        "tkinter",
        "tkinter.ttk",
        "tkinter.filedialog",
        "tkinter.messagebox",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=1,
)

cli_pyz = PYZ(cli_analysis.pure)
gui_pyz = PYZ(gui_analysis.pure)

cli_exe = EXE(
    cli_pyz,
    cli_analysis.scripts,
    [],
    exclude_binaries=True,
    name="hd2-bluecoin",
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
    icon=icon_arg,
)

gui_exe = EXE(
    gui_pyz,
    gui_analysis.scripts,
    [],
    exclude_binaries=True,
    name="HD2 BlueCoin Case",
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
    icon=icon_arg,
)

coll = COLLECT(
    cli_exe,
    cli_analysis.binaries,
    cli_analysis.datas,
    gui_exe,
    gui_analysis.binaries,
    gui_analysis.datas,
    strip=False,
    upx=False,
    name="HD2 BlueCoin Case",
)

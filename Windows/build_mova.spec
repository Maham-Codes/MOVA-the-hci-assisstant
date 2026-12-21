# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

project_dir = Path(SPECPATH).resolve()

# Collect MediaPipe and CustomTkinter package files needed at runtime.
mp_datas, mp_binaries, mp_hiddenimports = collect_all('mediapipe')
ctk_datas, ctk_binaries, ctk_hiddenimports = collect_all('customtkinter')

hiddenimports = (
    mp_hiddenimports
    + ctk_hiddenimports
    + collect_submodules('mediapipe.tasks')
    + collect_submodules('mova')
)

datas = (
    mp_datas
    + ctk_datas
    + [
        (str(project_dir / 'assets'), 'assets'),
        (str(project_dir / 'configs'), 'configs'),
    ]
)

binaries = mp_binaries + ctk_binaries

a = Analysis(
    [str(project_dir / 'run_mova.py')],
    pathex=[str(project_dir)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MOVA',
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
    uac_admin=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='MOVA',
)

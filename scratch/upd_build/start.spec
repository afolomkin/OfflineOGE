# -*- mode: python ; coding: utf-8 -*-

import os

#: Иконка окна и exe лежит в корне репозитория. Путь считается от spec-файла,
#: чтобы сборка не зависела от текущего каталога.
ICON = os.path.normpath(os.path.join(SPECPATH, '..', '..', 'chart.ico'))


a = Analysis(
    ['..\\..\\start.py'],
    pathex=[],
    binaries=[],
    datas=[(ICON, '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='start',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[ICON],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='start',
)

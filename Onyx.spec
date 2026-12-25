# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['battery_tray.py'],
    pathex=[],
    binaries=[],
    datas=[('ui', 'ui'), ('bin', 'bin'), ('icon.ico', '.'), ('rules.json', '.'), ('NOTICE.txt', '.')],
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
    a.binaries,
    a.datas,
    [],
    name='Onyx',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                      # UPX déclenche des faux positifs antivirus
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
)

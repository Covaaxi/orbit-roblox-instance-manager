# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

# QtWebEngine powers Orbit's in-app browser. Collect the Chromium runtime
# (QtWebEngineProcess.exe, icudtl.dat, .pak resources, locales and the QML
# plugins it needs) so the one-file exe can launch it.
datas, binaries, hiddenimports = [], [], []
for _mod in ('PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets'):
    _d, _b, _h = collect_all(_mod)
    datas += _d
    binaries += _b
    hiddenimports += _h
hiddenimports += ['PySide6.QtWebChannel', 'PySide6.QtNetwork', 'PySide6.QtPositioning',
                  'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtWebEngineWidgets']


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.QtCharts',
              'PySide6.QtDataVisualization', 'PySide6.QtSensors'],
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
    name='Orbit',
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
    icon=['design/orbit.ico'],
)

# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成单文件 Windows 可执行程序 dist/ZipMate.exe。"""

a = Analysis(
    ['app.py'],
    pathex=['.'],
    binaries=[],
    datas=[('ZipMate.ico', '.')],
    hiddenimports=[
        'core.archive',
        'core.splitter',
        'core.registry',
        'core.external',
        'ui.main_window',
        'pyzipper',
        'pyzipper.zipfile_aes',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PySide6.QtWebEngineCore',
        'PySide6.QtWebEngineWidgets',
        'PySide6.Qt3DCore',
        'PySide6.QtQml',
        'PySide6.QtQuick',
        'PySide6.QtMultimedia',
        'matplotlib',
        'numpy',
        'pandas',
        'tkinter',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ZipMate',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon='ZipMate.ico',
)

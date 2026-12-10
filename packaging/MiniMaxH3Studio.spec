# -*- mode: python ; coding: utf-8 -*-
"""Spec PyInstaller per MiniMax H3 Studio (app desktop nativa).

Build:
    py -m PyInstaller --noconfirm packaging\\MiniMaxH3Studio.spec

Output: dist\\MiniMaxH3Studio\\MiniMaxH3Studio.exe  (con --noconsole)
"""

block_cipher = None

a = Analysis(
    ["..\\app\\desktop.py"],
    pathex=[".."],
    binaries=[],
    datas=[
        ("..\\app\\ui\\index.html", "app\\ui"),
        ("..\\app\\ui\\static", "app\\ui\\static"),
        ("..\\app\\data\\prompt_library.json", "app\\data"),
        ("..\\app\\templates\\h3_ref2va_api.json", "app\\templates"),
        ("..\\config.json", "."),
        ("..\\requirements.txt", "."),
        ("..\\VERSION", "."),
    ],
    hiddenimports=[
        "app.main",
        "app.config",
        "app.asset_manager",
        "app.installer_manager",
        "app.supervisor",
        "app.comfy_client",
        "app.workflow_builder",
        "app.telemetry",
        "app.job_queue",
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.loops.asyncio",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
        "webview.platforms.edgechromium",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest"],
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
    name="MiniMaxH3Studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon="..\\app\\ui\\static\\icon.ico",
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="MiniMaxH3Studio",
)
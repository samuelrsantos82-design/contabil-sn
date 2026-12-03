# PyInstaller: gera dist/ContabilSN/ContabilSN.exe (rode a partir da pasta backend)
# pyinstaller ../packaging/contabil.spec --noconfirm
import os
block_cipher = None
a = Analysis(
    ["iniciar.py"],
    pathex=["."],
    datas=[("app/static", "static")],
    hiddenimports=["uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto",
                   "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ContabilSN", console=False,
          icon=os.path.join(SPECPATH, "icone.ico") if os.path.exists(os.path.join(SPECPATH, "icone.ico")) else None)
coll = COLLECT(exe, a.binaries, a.datas, name="ContabilSN")

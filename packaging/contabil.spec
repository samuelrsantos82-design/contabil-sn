# PyInstaller: gera backend/dist/ContabilSN/ContabilSN.exe
# Rode a partir da pasta backend: pyinstaller ../packaging/contabil.spec --noconfirm
import os

from PyInstaller.utils.hooks import collect_data_files

BACKEND = os.path.abspath(os.path.join(SPECPATH, "..", "backend"))
ICONE = os.path.join(SPECPATH, "icone.ico")

a = Analysis(
    [os.path.join(BACKEND, "iniciar.py")],
    pathex=[BACKEND],
    datas=[(os.path.join(BACKEND, "app", "static"), "static"),
           (os.path.join(BACKEND, "app", "dados"), "dados")] + collect_data_files("fpdf"),
    hiddenimports=["uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto",
                   "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ContabilSN", console=False,
          icon=ICONE if os.path.exists(ICONE) else None)
coll = COLLECT(exe, a.binaries, a.datas, name="ContabilSN")

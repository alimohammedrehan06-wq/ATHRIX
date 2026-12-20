# ATHRIX 2.0.0 PyInstaller spec: pyinstaller desktop/ATHRIX.spec  (run on Windows for .exe)
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
a = Analysis(
    [os.path.join(ROOT, "desktop", "athrix_desktop.py")],
    pathex=[ROOT], binaries=[],
    datas=[(os.path.join(ROOT, "dist"), "dist")],
    hiddenimports=["recallops.main", "uvicorn.logging", "uvicorn.loops.auto",
                   "uvicorn.protocols.http.auto", "uvicorn.protocols.websockets.auto",
                   "uvicorn.lifespan.on"],
    hookspath=[], runtime_hooks=[], excludes=["tkinter"], noarchive=False,
)
pyz = PYZ(a.pure)
ICON = os.path.join(ROOT, "desktop", "athrix.ico")
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ATHRIX",
          debug=False, strip=False, upx=False, console=True,
          icon=ICON if os.path.exists(ICON) else None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ATHRIX")

# PyInstaller spec: one folder with two launchers sharing the same files.
#   StyleLock.exe      windowed app (no console)
#   StyleLock-cli.exe  console twin used by Claude (--mcp) and scripts (--cli)
from PyInstaller.utils.hooks import collect_all
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
datas = [(os.path.join(ROOT, "ui"), "ui"), (os.path.join(ROOT, "assets"), "assets"),
         (os.path.join(ROOT, "cli.py"), "engine"), (os.path.join(ROOT, "stylelock"), "engine/stylelock")]
binaries, hidden = [], ["cli", "stylelock.mcp_server"]
for pkg in ("webview", "clr_loader", "pythonnet"):
    try:
        d, b, h = collect_all(pkg); datas += d; binaries += b; hidden += h
    except Exception:
        pass

a = Analysis([os.path.join(ROOT, "main.py")], pathex=[ROOT], datas=datas, binaries=binaries,
             hiddenimports=hidden, excludes=["tkinter", "matplotlib", "numpy"])
pyz = PYZ(a.pure)
ico = os.path.join(ROOT, "assets", "stylelock.ico")
app = EXE(pyz, a.scripts, [], exclude_binaries=True, name="StyleLock", console=False, icon=ico,
          version=os.path.join(SPECPATH, "version_info.txt"))
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="StyleLock-cli", console=True, icon=ico,
          version=os.path.join(SPECPATH, "version_info.txt"))
COLLECT(app, cli, a.binaries, a.datas, name="StyleLock")

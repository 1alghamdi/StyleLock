"""StyleLock launcher: opens the app in its own window (not a browser tab)."""
import os, shutil, subprocess, sys, time
from pathlib import Path

if "--cli" in sys.argv:                  # StyleLock.exe --cli ...  (same as python cli.py ...)
    sys.argv.remove("--cli")
    from cli import main as cli_main
    cli_main()
    sys.exit(0)

if "--mcp" in sys.argv:                  # started by Claude: speak MCP on stdio, no window
    from stylelock.mcp_server import run
    run()
    sys.exit(0)

from stylelock.server import start, ASSETS

W, H = 1280, 820


def run_webview(url):
    import webview                       # pip install pywebview  (uses Edge WebView2 on Windows)
    webview.create_window("StyleLock", url, width=W, height=H, min_size=(980, 640),
                          background_color="#0D0F1A")
    webview.start(icon=str(ASSETS / "stylelock.ico"))


def find_app_browser():
    cands = []
    for base in [os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")]:
        if base:
            cands += [Path(base) / "Microsoft/Edge/Application/msedge.exe", Path(base) / "Google/Chrome/Application/chrome.exe"]
    for c in cands:
        if c.is_file():
            return str(c)
    for n in ("msedge", "google-chrome", "chromium", "chrome"):
        p = shutil.which(n)
        if p:
            return p
    return None


def run_app_window(url):
    """Fallback: Edge/Chrome 'app mode' = its own window without tabs or address bar."""
    exe = find_app_browser()
    if not exe:
        return False
    profile = Path.home() / "Documents" / "StyleLock" / ".window"
    p = subprocess.Popen([exe, f"--app={url}", f"--window-size={W},{H}", f"--user-data-dir={profile}",
                          "--no-first-run", "--no-default-browser-check"])
    p.wait()                             # app closes when the window closes
    return True


def main():
    url, srv = start()
    try:
        run_webview(url)
    except Exception:
        if not run_app_window(url):
            import webbrowser
            webbrowser.open(url)
            print(f"StyleLock: {url}  (close this window to quit)")
            while True:
                time.sleep(3600)
    srv.shutdown()


if __name__ == "__main__":
    main()

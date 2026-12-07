"""StyleLock local API + UI server (127.0.0.1 only)."""
import base64, json, os, re, shutil, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import engine, __version__

APP_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))   # works inside the .exe too
UI_FILE = APP_DIR / "ui" / "index.html"
ASSETS = APP_DIR / "assets"

HOME = Path(os.environ.get("STYLELOCK_HOME") or (Path.home() / "Documents" / "StyleLock"))
DIRS = {"refs": HOME / "References", "out": HOME / "Images"}
SETTINGS = HOME / "settings.json"
STYLES = HOME / "styles.json"
SAFE = re.compile(r"^[\w\- .()؀-ۿ]+\.(png|jpg|jpeg|webp)$", re.I)
LOCK = threading.Lock()


def init_home():
    for d in DIRS.values():
        d.mkdir(parents=True, exist_ok=True)
    if not SETTINGS.exists():
        s = {"account_id": "", "api_token": "", "model": "klein-9b", "aspect": "1:1", "transparent": False}
        for env in [APP_DIR / ".env", Path.cwd() / ".env"]:          # import an old .env once
            if env.is_file():
                for line in env.read_text(encoding="utf-8").splitlines():
                    if line.startswith("CF_ACCOUNT_ID="): s["account_id"] = line.split("=", 1)[1].strip()
                    if line.startswith("CF_API_TOKEN="): s["api_token"] = line.split("=", 1)[1].strip()
                break
        SETTINGS.write_text(json.dumps(s, indent=1), encoding="utf-8")
    if not STYLES.exists():
        STYLES.write_text("[]", encoding="utf-8")


def jload(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def files(folder):
    d = DIRS[folder]
    fs = [p for p in d.iterdir() if p.is_file() and SAFE.match(p.name)]
    fs.sort(key=lambda p: -p.stat().st_mtime)
    return [p.name for p in fs]


def safe_name(s, default="image"):
    s = re.sub(r"[^\w\-؀-ۿ]+", "_", s or "").strip("_")[:40]
    return s or default


def open_folder(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        if isinstance(body, bytes):
            data = body
        else:
            data = (json.dumps(body, ensure_ascii=False) if ctype == "application/json" else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ("text" in ctype or "json" in ctype) else ""))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    # ---------------- GET ----------------
    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path in ("/", "/index.html"):
            return self.send(200, UI_FILE.read_text(encoding="utf-8"), "text/html")
        if path.startswith("/asset/"):
            f = ASSETS / path[7:]
            if f.is_file() and f.parent == ASSETS:
                return self.send(200, f.read_bytes(), "image/png" if f.suffix == ".png" else "image/svg+xml")
        if path == "/api/state":
            s = jload(SETTINGS, {})
            return self.send(200, {
                "version": __version__, "home": str(HOME),
                "configured": bool(s.get("account_id") and s.get("api_token")),
                "settings": {k: v for k, v in s.items() if k != "api_token"},
                "token_set": bool(s.get("api_token")),
                "models": engine.MODELS, "aspects": list(engine.ASPECTS),
                "refs": files("refs"), "images": files("out"), "styles": jload(STYLES, [])})
        m = re.match(r"^/file/(refs|out)/(.+)$", path)
        if m and SAFE.match(m.group(2)):
            f = DIRS[m.group(1)] / m.group(2)
            if f.is_file():
                return self.send(200, f.read_bytes(), "image/png")
        if path.startswith("/meta/") and SAFE.match(path[6:]):
            f = (DIRS["out"] / path[6:]).with_suffix(".json")
            return self.send(200, jload(f, {}))
        self.send(404, {"error": "not found"})

    # ---------------- POST ----------------
    def do_POST(self):
        path = urlparse(self.path).path
        try:
            b = self.body()
        except Exception:
            return self.send(400, {"ok": False, "error": "طلب غير صالح"})
        try:
            return self.route(path, b)
        except engine.EngineError as e:
            return self.send(200, {"ok": False, "error": str(e)})
        except Exception as e:
            return self.send(200, {"ok": False, "error": f"خطأ: {e}"})

    def route(self, path, b):
        s = jload(SETTINGS, {})
        if path == "/api/generate":
            prompt = (b.get("prompt") or "").strip()
            if not prompt:
                return self.send(200, {"ok": False, "error": "اكتب وصف الصورة"})
            refs = [DIRS["refs"] / r for r in b.get("refs", []) if SAFE.match(r) and (DIRS["refs"] / r).is_file()]
            with LOCK:
                res = engine.generate(s.get("account_id"), s.get("api_token"), prompt, refs,
                                      model=b.get("model", "klein-9b"), aspect=b.get("aspect", "1:1"),
                                      variants=min(4, max(1, int(b.get("variants", 1)))),
                                      transparent=bool(b.get("transparent")),
                                      seed=(int(b["seed"]) if str(b.get("seed", "")).strip().isdigit() else None),
                                      lock_style=bool(b.get("lock_style", True)), out_dir=DIRS["out"],
                                      name=safe_name(b.get("name") or prompt.split(",")[0], "image"))
            return self.send(200, {"ok": True, "images": [Path(r["path"]).name for r in res], "results": res})
        if path == "/api/settings":
            for k in ("account_id", "model", "aspect", "transparent"):
                if k in b:
                    s[k] = b[k]
            if b.get("api_token"):
                s["api_token"] = b["api_token"].strip()
            SETTINGS.write_text(json.dumps(s, indent=1), encoding="utf-8")
            return self.send(200, {"ok": True})
        if path == "/api/verify":
            ok, msg = engine.verify(b.get("account_id") or s.get("account_id"), b.get("api_token") or s.get("api_token"))
            return self.send(200, {"ok": ok, "message": msg})
        if path == "/api/clean":
            f = b.get("file", "")
            if SAFE.match(f) and (DIRS["out"] / f).is_file():
                return self.send(200, {"ok": True, "file": Path(engine.clean_file(DIRS["out"] / f)).name})
            return self.send(200, {"ok": False, "error": "الملف غير موجود"})
        if path == "/api/to_ref":
            f = b.get("file", "")
            if SAFE.match(f) and (DIRS["out"] / f).is_file():
                shutil.copy(DIRS["out"] / f, DIRS["refs"] / f)
                return self.send(200, {"ok": True})
            return self.send(200, {"ok": False})
        if path == "/api/delete":
            f, folder = b.get("file", ""), b.get("folder", "out")
            if folder in DIRS and SAFE.match(f) and (DIRS[folder] / f).is_file():
                (DIRS[folder] / f).unlink()
                meta = (DIRS[folder] / f).with_suffix(".json")
                if meta.exists():
                    meta.unlink()
                return self.send(200, {"ok": True})
            return self.send(200, {"ok": False})
        if path == "/api/upload_ref":
            raw = b.get("data", "").split(",")[-1]
            name = Path(b.get("name", "ref.png")).stem
            ext = Path(b.get("name", "x.png")).suffix.lower() if Path(b.get("name", "")).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") else ".png"
            target = DIRS["refs"] / (safe_name(name, "ref") + ext)
            target.write_bytes(base64.b64decode(raw))
            return self.send(200, {"ok": True, "name": target.name})
        if path == "/api/styles":
            STYLES.write_text(json.dumps(b.get("styles", []), ensure_ascii=False, indent=1), encoding="utf-8")
            return self.send(200, {"ok": True})
        if path == "/api/open":
            open_folder(DIRS.get(b.get("folder", "out"), HOME))
            return self.send(200, {"ok": True})
        return self.send(404, {"ok": False})


def start(port=0):
    """Start the server in a background thread. Returns the URL."""
    init_home()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}", srv

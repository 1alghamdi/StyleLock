"""StyleLock local API + UI server (127.0.0.1 only). Projects, background job queue, thumbnails, usage meter."""
import base64, datetime, json, os, re, shutil, subprocess, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse, parse_qs

from PIL import Image

from . import engine, __version__

APP_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))   # works inside the .exe too
UI_FILE = APP_DIR / "ui" / "index.html"
ASSETS = APP_DIR / "assets"

HOME = Path(os.environ.get("STYLELOCK_HOME") or (Path.home() / "Documents" / "StyleLock"))
PROJECTS = HOME / "Projects"
TRASH = HOME / ".trash"
SETTINGS = HOME / "settings.json"
USAGE = HOME / "usage.json"
IMG_RE = re.compile(r"^[^/\\:*?\"<>|]{1,120}\.(png|jpg|jpeg|webp)$", re.I)
PID_RE = re.compile(r"^[a-z0-9\-]{3,64}$")
# approximate neurons per 1024x1024 image (Cloudflare pricing page) + a little per reference
NEURONS = {"klein-9b": 1364, "klein-4b": 104, "dev": 450}
REF_NEURONS = {"klein-9b": 120, "klein-4b": 15, "dev": 40}
DAILY_FREE = 10000
FILE_LOCK = threading.Lock()


# ---------------------------------------------------------------- helpers
def jload(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def jsave(p, data):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def utc_day():
    return datetime.datetime.utcnow().strftime("%Y-%m-%d")


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24]
    return f"{s or 'project'}-{uuid.uuid4().hex[:6]}"


def safe_file(name, default="image"):
    stem = re.sub(r"[^\w\-؀-ۿ]+", "_", name or "").strip("_")[:50]
    return stem or default


def pdir(pid):
    if not PID_RE.match(pid or ""):
        raise engine.EngineError("Invalid project")
    d = PROJECTS / pid
    if not (d / "project.json").is_file():
        raise engine.EngineError("Project not found")
    return d


def make_thumb(src, max_side=480):
    src = Path(src)
    th = src.parent / ".thumbs" / (src.stem + ".png")
    try:
        th.parent.mkdir(exist_ok=True)
        if not th.exists() or th.stat().st_mtime < src.stat().st_mtime:
            im = Image.open(src)
            im.thumbnail((max_side, max_side), Image.LANCZOS)
            im.save(th, "PNG")
    except Exception:
        return src
    return th


def open_path(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        pass


# ---------------------------------------------------------------- settings / usage
def settings():
    return jload(SETTINGS, {})


def usage_today():
    u = jload(USAGE, {})
    return u if u.get("day") == utc_day() else {"day": utc_day(), "neurons": 0, "images": 0}


def add_usage(model, refs, n):
    with FILE_LOCK:
        u = usage_today()
        u["neurons"] += (NEURONS.get(model, 1000) + REF_NEURONS.get(model, 50) * refs) * n
        u["images"] += n
        jsave(USAGE, u)


def usage_info():
    u = usage_today()
    left = max(0, DAILY_FREE - u["neurons"])
    return {"used_neurons": u["neurons"], "images_today": u["images"], "free": DAILY_FREE, "left_neurons": left,
            "left_images": {m: left // NEURONS[m] for m in NEURONS}}


# ---------------------------------------------------------------- projects
DEFAULT_PREFS = {"model": "klein-9b", "aspect": "1:1", "count": 1, "transparent": False, "lock": True}


def new_project(name, note=""):
    pid = slug(name)
    d = PROJECTS / pid
    (d / "References").mkdir(parents=True)
    (d / "Images").mkdir()
    s = settings()
    prefs = dict(DEFAULT_PREFS, model=s.get("model", "klein-9b"), aspect=s.get("aspect", "1:1"))
    jsave(d / "project.json", {"name": name.strip()[:60] or "Project", "note": note, "created": now(), "updated": now(),
                              "prefs": prefs, "refs_off": [], "favorites": [], "draft": ""})
    return pid


def project_summary(pid):
    d = PROJECTS / pid
    p = jload(d / "project.json", {})
    imgs = sorted([f for f in (d / "Images").glob("*.png") if IMG_RE.match(f.name)], key=lambda f: -f.stat().st_mtime)
    refs = [f for f in (d / "References").iterdir() if f.is_file() and IMG_RE.match(f.name)]
    return {"id": pid, "name": p.get("name", pid), "note": p.get("note", ""), "updated": p.get("updated", ""),
            "created": p.get("created", ""), "images": len(imgs), "refs": len(refs),
            "cover": imgs[0].name if imgs else (refs[0].name if refs else None),
            "cover_kind": "images" if imgs else ("refs" if refs else None)}


def list_projects():
    PROJECTS.mkdir(parents=True, exist_ok=True)
    out = [project_summary(d.name) for d in PROJECTS.iterdir() if (d / "project.json").is_file()]
    out.sort(key=lambda p: p["updated"], reverse=True)
    return out


def project_full(pid):
    d = pdir(pid)
    p = jload(d / "project.json", {})
    off = set(p.get("refs_off", []))
    refs = sorted([f for f in (d / "References").iterdir() if f.is_file() and IMG_RE.match(f.name)],
                  key=lambda f: f.stat().st_mtime)
    images = []
    for f in sorted((d / "Images").glob("*.png"), key=lambda f: -f.stat().st_mtime):
        if not IMG_RE.match(f.name):
            continue
        m = jload(f.with_suffix(".json"), {})
        images.append({"name": f.name, "prompt": m.get("prompt", ""), "seed": m.get("seed"), "model": m.get("model"),
                       "aspect": m.get("aspect"), "refs": m.get("refs", []), "batch": m.get("batch", f.stem),
                       "transparent": m.get("transparent", False), "time": m.get("time", ""),
                       "cleaned_from": m.get("cleaned_from")})
    return {"id": pid, **p, "refs": [{"name": f.name, "on": f.name not in off} for f in refs], "images": images,
            "path": str(d)}


def update_project(pid, b):
    d = pdir(pid)
    with FILE_LOCK:
        p = jload(d / "project.json", {})
        if "name" in b and b["name"].strip():
            p["name"] = b["name"].strip()[:60]
        if "note" in b:
            p["note"] = b["note"][:2000]
        if "prefs" in b:
            p["prefs"] = {**p.get("prefs", DEFAULT_PREFS), **{k: v for k, v in b["prefs"].items() if k in DEFAULT_PREFS}}
        if "draft" in b:
            p["draft"] = b["draft"][:4000]
        if "ref_toggle" in b:
            off = set(p.get("refs_off", []))
            n, on = b["ref_toggle"]["name"], b["ref_toggle"]["on"]
            off.discard(n) if on else off.add(n)
            p["refs_off"] = sorted(off)
        if "refs_only" in b:                       # turn exactly these on, the rest off
            allr = [f.name for f in (d / "References").iterdir() if f.is_file()]
            p["refs_off"] = sorted(set(allr) - set(b["refs_only"]))
        if "favorite" in b:
            fav = set(p.get("favorites", []))
            n, on = b["favorite"]["name"], b["favorite"]["on"]
            fav.add(n) if on else fav.discard(n)
            p["favorites"] = sorted(fav)
        p["updated"] = now()
        jsave(d / "project.json", p)


def touch(pid):
    update_project(pid, {})


# ---------------------------------------------------------------- jobs (background queue, one at a time)
JOBS = {}
QUEUE = []
QCOND = threading.Condition()


def submit_job(pid, b):
    d = pdir(pid)
    prompt = (b.get("prompt") or "").strip()
    if not prompt:
        raise engine.EngineError("Write a prompt")
    s = settings()
    if not (s.get("account_id") and s.get("api_token")):
        raise engine.EngineError("Connect your Cloudflare account in Settings first")
    p = jload(d / "project.json", {})
    note = (p.get("note") or "").strip()
    refs = [n for n in b.get("refs", []) if IMG_RE.match(n) and (d / "References" / n).is_file()][:engine.MAX_REFS]
    count = min(4, max(1, int(b.get("count", 1))))
    seed = int(b["seed"]) if str(b.get("seed", "")).strip().isdigit() else None
    job = {"id": uuid.uuid4().hex[:10], "project": pid, "prompt": prompt, "full_prompt": (prompt + (". " + note if note else "")),
           "refs": refs, "model": b.get("model", "klein-9b"), "aspect": b.get("aspect", "1:1"), "count": count,
           "transparent": bool(b.get("transparent")), "lock": bool(b.get("lock", True)), "seed": seed,
           "status": "queued", "done": 0, "images": [], "error": None, "created": time.time()}
    with QCOND:
        JOBS[job["id"]] = job
        QUEUE.append(job["id"])
        QCOND.notify()
    return job


def worker():
    while True:
        with QCOND:
            while not QUEUE:
                QCOND.wait()
            jid = QUEUE.pop(0)
        job = JOBS[jid]
        job["status"] = "running"
        try:
            d = pdir(job["project"])
            s = settings()
            batch = uuid.uuid4().hex[:8]
            for i in range(job["count"]):
                seed = job["seed"] + i if job["seed"] is not None else None
                res = engine.generate(s.get("account_id"), s.get("api_token"), job["full_prompt"],
                                      [d / "References" / r for r in job["refs"]], model=job["model"],
                                      aspect=job["aspect"], variants=1, transparent=job["transparent"], seed=seed,
                                      lock_style=job["lock"], out_dir=d / "Images",
                                      name=safe_file(job["prompt"].split(",")[0].split(".")[0][:40]))
                for r in res:
                    path = Path(r["path"])
                    meta = jload(path.with_suffix(".json"), {})
                    meta.update({"prompt": job["prompt"], "batch": batch, "time": now()})
                    jsave(path.with_suffix(".json"), meta)
                    make_thumb(path)
                    job["images"].append(path.name)
                add_usage(job["model"], len(job["refs"]), 1)
                job["done"] = i + 1
            job["status"] = "done"
            touch(job["project"])
        except engine.EngineError as e:
            job["status"], job["error"] = "error", str(e)
        except Exception as e:
            job["status"], job["error"] = "error", f"Unexpected error: {e}"


# ---------------------------------------------------------------- first run / migration
def _cli_exe():
    """Console twin of the windowed StyleLock.exe (stdio works reliably in a console exe)."""
    c = Path(sys.executable).with_name("StyleLock-cli.exe")
    return c if c.is_file() else Path(sys.executable)


def sync_engine():
    """Keep a plain-Python copy of the engine in the data folder (HOME/engine).
    A cloud Claude chat linked to this computer only sees folders the user shares; with this copy,
    sharing Documents/StyleLock alone is enough for it to run `python3 engine/cli.py`."""
    src = APP_DIR / "engine" if (APP_DIR / "engine" / "cli.py").is_file() else APP_DIR
    dst = HOME / "engine"
    try:
        stamp = dst / "VERSION"
        if stamp.is_file() and stamp.read_text().strip() == __version__:
            return
        (dst / "stylelock").mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / "cli.py", dst / "cli.py")
        for f in (src / "stylelock").glob("*.py"):
            shutil.copy2(f, dst / "stylelock" / f.name)
        stamp.write_text(__version__)
    except Exception:
        pass


def write_app_info():
    """Tell other tools (Claude skills, scripts) where StyleLock is installed and how to run its CLI."""
    if os.environ.get("STYLELOCK_HOME"):          # run from elsewhere (e.g. a linked cloud chat): don't overwrite
        return
    if getattr(sys, "frozen", False):
        cli = [str(_cli_exe()), "--cli"]
    else:
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
            exe = exe.parent / "python.exe"
        cli = [str(exe), str(APP_DIR / "cli.py")]
    try:
        jsave(HOME / "app.json", {"version": __version__, "app_dir": str(APP_DIR), "cli": cli, "home": str(HOME),
                                  "engine": str(HOME / "engine" / "cli.py"), "updated": now()})
    except Exception:
        pass
    sync_engine()


def init_home():
    PROJECTS.mkdir(parents=True, exist_ok=True)
    write_app_info()
    if not SETTINGS.exists():
        s = {"account_id": "", "api_token": "", "model": "klein-9b", "aspect": "1:1"}
        for env in [APP_DIR / ".env", Path.cwd() / ".env"]:          # import an old .env once
            if env.is_file():
                for line in env.read_text(encoding="utf-8").splitlines():
                    if line.startswith("CF_ACCOUNT_ID="): s["account_id"] = line.split("=", 1)[1].strip()
                    if line.startswith("CF_API_TOKEN="): s["api_token"] = line.split("=", 1)[1].strip()
                break
        jsave(SETTINGS, s)
    old_refs, old_imgs = HOME / "References", HOME / "Images"     # v0.2 layout -> one project
    if (old_refs.is_dir() or old_imgs.is_dir()) and not any(PROJECTS.iterdir()):
        pid = new_project("My first project")
        for src, dst in [(old_refs, "References"), (old_imgs, "Images")]:
            if src.is_dir():
                for f in src.iterdir():
                    if f.is_file():
                        shutil.move(str(f), PROJECTS / pid / dst / f.name)
                shutil.rmtree(src, ignore_errors=True)


# ---------------------------------------------------------------- Claude connection (MCP)
def mcp_command():
    """Command that starts StyleLock's MCP server (works for the .exe and for a Python checkout)."""
    if getattr(sys, "frozen", False):
        return str(_cli_exe()), ["--mcp"]
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        exe = exe.parent / "python.exe"                      # MCP needs a console interpreter for stdio
    return str(exe), [str(APP_DIR / "main.py"), "--mcp"]


def _desktop_config_dirs():
    """Every place Claude Desktop may keep its settings (normal installer + Microsoft Store/MSIX build)."""
    dirs = []
    if sys.platform.startswith("win"):
        appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        dirs.append(appdata / "Claude")
        pk = local / "Packages"
        if pk.is_dir():
            dirs += [d / "LocalCache" / "Roaming" / "Claude" for d in pk.glob("*Claude*") if d.is_dir()]
    elif sys.platform == "darwin":
        dirs.append(Path.home() / "Library/Application Support/Claude")
    else:
        dirs.append(Path.home() / ".config/Claude")
    return dirs


def _desktop_installed():
    if any(d.is_dir() for d in _desktop_config_dirs()):
        return True
    if sys.platform.startswith("win"):
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        if any(c.exists() for c in [local / "AnthropicClaude", local / "Programs" / "Claude"]):
            return True
        pk = local / "Packages"
        return pk.is_dir() and any(pk.glob("*Claude*"))
    if sys.platform == "darwin":
        return Path("/Applications/Claude.app").exists()
    return False


def _code_config():
    """Claude Code keeps user-level MCP servers in ~/.claude.json (present once Claude Code has run)."""
    return Path.home() / ".claude.json"


def _code_installed():
    if shutil.which("claude"):
        return True
    home = Path.home()
    cands = [home / ".local" / "bin" / "claude.exe", home / ".local" / "bin" / "claude",
             Path(os.environ.get("APPDATA", home)) / "npm" / "claude.cmd", home / ".claude" / "local" / "claude"]
    return any(c.exists() for c in cands) or _code_config().exists()


def _write_server(cfg, on):
    data = jload(cfg, {}) if cfg.exists() else {}
    if cfg.exists():
        shutil.copy(cfg, cfg.with_name(cfg.name + ".stylelock-backup"))
    servers = data.setdefault("mcpServers", {})
    if on:
        cmd, args = mcp_command()
        servers["stylelock"] = {"command": cmd, "args": args} if cfg.name != ".claude.json" else {"type": "stdio", "command": cmd, "args": args, "env": {}}
    else:
        servers.pop("stylelock", None)
    jsave(cfg, data)


def _connected(cfg):
    return "stylelock" in jload(cfg, {}).get("mcpServers", {})


def claude_running():
    if not sys.platform.startswith("win"):
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Claude.exe", "/NH"], capture_output=True, text=True, timeout=10,
                             creationflags=0x08000000).stdout
        return "claude.exe" in out.lower()
    except Exception:
        return False


def claude_status():
    desk_dirs = [d for d in _desktop_config_dirs() if d.is_dir()]
    desktop = {"installed": _desktop_installed(),
               "connected": bool(desk_dirs) and all(_connected(d / "claude_desktop_config.json") for d in desk_dirs),
               "running": claude_running(), "download": "https://claude.ai/download"}
    code = {"installed": _code_installed(), "connected": _connected(_code_config()),
            "download": "https://docs.claude.com/en/docs/claude-code/setup"}
    return {"desktop": desktop, "code": code, "any_installed": desktop["installed"] or code["installed"],
            "connected": desktop["connected"] or code["connected"]}


def claude_connect(on=True):
    """Connect (or disconnect) StyleLock to every Claude app found on this computer. No terminal needed."""
    done, notes = [], []
    desk_dirs = _desktop_config_dirs()
    if _desktop_installed():
        targets = [d for d in desk_dirs if d.is_dir()] or desk_dirs[:1]
        for d in targets:
            d.mkdir(parents=True, exist_ok=True)
            _write_server(d / "claude_desktop_config.json", on)
        done.append("Claude Desktop")
    if _code_installed():
        _write_server(_code_config(), on)
        done.append("Claude Code")
    if on and not done:
        raise engine.EngineError("NOT_INSTALLED")
    return done


def restart_claude():
    if not sys.platform.startswith("win"):
        raise engine.EngineError("Restart Claude yourself on this system.")
    flags = 0x08000000
    subprocess.run(["taskkill", "/IM", "Claude.exe", "/F"], capture_output=True, creationflags=flags)
    time.sleep(1.5)
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    for exe in [local / "AnthropicClaude" / "claude.exe", local / "Programs" / "Claude" / "Claude.exe"]:
        if exe.exists():
            subprocess.Popen([str(exe)], creationflags=flags)
            return True
    return False                                             # Store build: the user opens Claude again


# ---------------------------------------------------------------- HTTP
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

    def do_GET(self):
        u = urlparse(self.path)
        path, q = unquote(u.path), parse_qs(u.query)
        try:
            if path in ("/", "/index.html"):
                return self.send(200, UI_FILE.read_text(encoding="utf-8"), "text/html")
            if path.startswith("/asset/"):
                f = ASSETS / path[7:]
                if f.is_file() and f.parent == ASSETS:
                    return self.send(200, f.read_bytes(), "image/png" if f.suffix == ".png" else "image/svg+xml")
            if path == "/api/claude":
                return self.send(200, claude_status())
            if path == "/api/state":
                s = settings()
                return self.send(200, {"version": __version__, "home": str(HOME),
                                       "configured": bool(s.get("account_id") and s.get("api_token")),
                                       "account_id": s.get("account_id", ""), "defaults": {"model": s.get("model", "klein-9b"), "aspect": s.get("aspect", "1:1")},
                                       "models": engine.MODELS, "aspects": list(engine.ASPECTS),
                                       "projects": list_projects(), "usage": usage_info()})
            m = re.match(r"^/api/project/([^/]+)$", path)
            if m:
                return self.send(200, project_full(m.group(1)))
            if path == "/api/jobs":
                pid = (q.get("project") or [""])[0]
                cutoff = time.time() - 3600
                jobs = [j for j in JOBS.values() if (not pid or j["project"] == pid) and (j["status"] in ("queued", "running") or j["created"] > cutoff)]
                return self.send(200, {"jobs": sorted(jobs, key=lambda j: j["created"]), "usage": usage_info()})
            m = re.match(r"^/f/([^/]+)/(refs|images)/(thumb/)?(.+)$", path)
            if m and IMG_RE.match(m.group(4)):
                d = pdir(m.group(1)) / ("References" if m.group(2) == "refs" else "Images")
                f = d / m.group(4)
                if f.is_file():
                    if m.group(3):
                        f = make_thumb(f)
                    return self.send(200, f.read_bytes(), "image/png" if f.suffix.lower() == ".png" else "image/jpeg")
        except engine.EngineError as e:
            return self.send(404, {"error": str(e)})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            b = self.body()
        except Exception:
            return self.send(400, {"ok": False, "error": "Bad request"})
        try:
            return self.route(path, b)
        except engine.EngineError as e:
            return self.send(200, {"ok": False, "error": str(e)})
        except Exception as e:
            return self.send(200, {"ok": False, "error": f"Error: {e}"})

    def route(self, path, b):
        if path == "/api/settings":
            s = settings()
            for k in ("account_id", "model", "aspect"):
                if k in b:
                    s[k] = str(b[k]).strip()
            if b.get("api_token"):
                s["api_token"] = b["api_token"].strip()
            jsave(SETTINGS, s)
            return self.send(200, {"ok": True})
        if path == "/api/verify":
            s = settings()
            ok, msg = engine.verify(b.get("account_id") or s.get("account_id"), b.get("api_token") or s.get("api_token"))
            return self.send(200, {"ok": ok, "message": msg})
        if path == "/api/claude/connect":
            try:
                done = claude_connect(bool(b.get("on", True)))
            except engine.EngineError as e:
                if str(e) == "NOT_INSTALLED":
                    return self.send(200, {"ok": False, "not_installed": True, **claude_status()})
                raise
            return self.send(200, {"ok": True, "done": done, **claude_status()})
        if path == "/api/claude/restart":
            return self.send(200, {"ok": True, "reopened": restart_claude()})
        if path == "/api/projects/create":
            return self.send(200, {"ok": True, "id": new_project(b.get("name") or "New project", b.get("note", ""))})
        m = re.match(r"^/api/project/([^/]+)/(.+)$", path)
        if not m:
            return self.send(404, {"ok": False})
        pid, act = m.group(1), m.group(2)
        d = pdir(pid)
        if act == "update":
            update_project(pid, b)
            return self.send(200, {"ok": True})
        if act == "delete":
            TRASH.mkdir(exist_ok=True)
            target = TRASH / f"{pid}-{int(time.time())}"
            try:
                os.replace(d, target)                      # fast move on the same drive
            except OSError:
                try:
                    shutil.copytree(d, target)
                    shutil.rmtree(d, ignore_errors=True)
                except Exception as e:
                    raise engine.EngineError(f"Could not delete the project. Close any folder or image from it and try again. ({e})")
            if d.exists():
                raise engine.EngineError("Some project files are open in another program. Close them and try again.")
            return self.send(200, {"ok": True})
        if act == "generate":
            job = submit_job(pid, b)
            return self.send(200, {"ok": True, "job": job})
        if act == "upload_refs":
            names = []
            for it in b.get("files", [])[:30]:
                raw = base64.b64decode(it.get("data", "").split(",")[-1])
                ext = Path(it.get("name", "x.png")).suffix.lower()
                ext = ext if ext in (".png", ".jpg", ".jpeg", ".webp") else ".png"
                name = safe_file(Path(it.get("name", "ref")).stem, "ref") + ext
                t = d / "References" / name
                k = 2
                while t.exists():
                    t = d / "References" / f"{Path(name).stem}_{k}{ext}"; k += 1
                t.write_bytes(raw)
                names.append(t.name)
            touch(pid)
            return self.send(200, {"ok": True, "names": names})
        if act == "ref_delete":
            f = d / "References" / b.get("name", "")
            if IMG_RE.match(f.name) and f.is_file():
                f.unlink()
            return self.send(200, {"ok": True})
        if act == "image_to_ref":
            src = d / "Images" / b.get("name", "")
            if IMG_RE.match(src.name) and src.is_file():
                shutil.copy(src, d / "References" / src.name)
                touch(pid)
                return self.send(200, {"ok": True})
            return self.send(200, {"ok": False, "error": "Image not found"})
        if act == "image_delete":
            for n in b.get("names", [b.get("name", "")]):
                f = d / "Images" / n
                if IMG_RE.match(f.name) and f.is_file():
                    f.unlink()
                    for extra in (f.with_suffix(".json"), d / "Images" / ".thumbs" / f.name):
                        if extra.exists():
                            extra.unlink()
            return self.send(200, {"ok": True})
        if act == "image_clean":
            src = d / "Images" / b.get("name", "")
            if not (IMG_RE.match(src.name) and src.is_file()):
                return self.send(200, {"ok": False, "error": "Image not found"})
            dst = Path(engine.clean_file(src))
            meta = jload(src.with_suffix(".json"), {})
            meta.update({"transparent": True, "cleaned_from": src.name, "time": now()})
            jsave(dst.with_suffix(".json"), meta)
            make_thumb(dst)
            return self.send(200, {"ok": True, "name": dst.name})
        if act == "open":
            sub = {"refs": "References", "images": "Images"}.get(b.get("folder"), "")
            target = d / sub if sub else d
            if b.get("name"):
                f = target / b["name"]
                if sys.platform.startswith("win") and f.is_file():
                    subprocess.Popen(["explorer", "/select,", str(f)])
                    return self.send(200, {"ok": True})
            open_path(target)
            return self.send(200, {"ok": True})
        return self.send(404, {"ok": False})


def start(port=0):
    """Start the server and the job worker in background threads. Returns (url, server)."""
    init_home()
    threading.Thread(target=worker, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}", srv

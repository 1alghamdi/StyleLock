"""StyleLock MCP server (stdio). Lets Claude Desktop / Claude Code generate images with StyleLock projects.
Run: StyleLock.exe --mcp   (or: python main.py --mcp)"""
import base64, io, json, os, shutil, sys, threading, time
from pathlib import Path

from PIL import Image

from . import server, engine, __version__

PROTOCOL = "2025-06-18"
QUALITY = {"quality": "klein-9b", "fast": "klein-4b", "max": "dev"}

TOOLS = [
    {"name": "list_projects",
     "description": "List StyleLock projects (name, number of images and references, active references).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "create_project",
     "description": "Create a new StyleLock project.",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string"},
         "style_note": {"type": "string", "description": "Optional text added to every prompt in this project"}},
         "required": ["name"]}},
    {"name": "generate_image",
     "description": ("Generate images in a StyleLock project. Uses the project's ACTIVE reference images (max 4) so the "
                     "result matches their style, plus the project's style note. Write the prompt in English. "
                     "Each image uses the user's free daily Cloudflare quota (quality ~7/day, fast ~95/day)."),
     "inputSchema": {"type": "object", "properties": {
         "project": {"type": "string", "description": "Project name (or id)"},
         "prompt": {"type": "string"},
         "count": {"type": "integer", "minimum": 1, "maximum": 4, "default": 1},
         "quality": {"type": "string", "enum": ["quality", "fast", "max"], "description": "Default: the project's setting"},
         "size": {"type": "string", "enum": list(engine.ASPECTS), "description": "Aspect ratio. Default: project setting"},
         "transparent": {"type": "boolean", "description": "Remove the white background"},
         "seed": {"type": "integer"}},
         "required": ["project", "prompt"]}},
    {"name": "add_reference",
     "description": "Add an image file from this computer to a project's reference images.",
     "inputSchema": {"type": "object", "properties": {
         "project": {"type": "string"}, "file_path": {"type": "string"}}, "required": ["project", "file_path"]}},
    {"name": "remove_background",
     "description": "Make the white background of a PNG transparent. Saves a new *_clear.png next to it.",
     "inputSchema": {"type": "object", "properties": {"file_path": {"type": "string"}}, "required": ["file_path"]}},
]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def find_project(name):
    for p in server.list_projects():
        if p["id"] == name or p["name"].strip().lower() == (name or "").strip().lower():
            return p["id"]
    names = ", ".join(p["name"] for p in server.list_projects()) or "none"
    raise engine.EngineError(f"No project named '{name}'. Projects: {names}")


def preview(path, side=512):
    im = Image.open(path)
    im.thumbnail((side, side), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def text(t):
    return {"content": [{"type": "text", "text": t}]}


def call_tool(name, a):
    if name == "list_projects":
        out = []
        for p in server.list_projects():
            full = server.project_full(p["id"])
            on = [r["name"] for r in full["refs"] if r["on"]]
            out.append(f"- {p['name']}: {p['images']} images, {p['refs']} references (active: {', '.join(on[:4]) or 'none'})")
        return text("\n".join(out) or "No projects yet.")
    if name == "create_project":
        pid = server.new_project(a["name"], a.get("style_note", ""))
        return text(f"Created project '{a['name']}' ({server.PROJECTS / pid}). Add reference images with add_reference.")
    if name == "generate_image":
        pid = find_project(a["project"])
        P = server.project_full(pid)
        pr = P.get("prefs", {})
        refs = [r["name"] for r in P["refs"] if r["on"]][:engine.MAX_REFS]
        job = server.submit_job(pid, {"prompt": a["prompt"], "refs": refs,
                                      "model": QUALITY.get(a.get("quality"), pr.get("model", "klein-9b")),
                                      "aspect": a.get("size") or pr.get("aspect", "1:1"),
                                      "count": a.get("count") or 1,
                                      "transparent": a.get("transparent", pr.get("transparent", False)),
                                      "lock": pr.get("lock", True), "seed": a.get("seed")})
        while job["status"] in ("queued", "running"):
            time.sleep(0.4)
        if job["status"] == "error":
            raise engine.EngineError(job["error"])
        content = [{"type": "text", "text": f"Generated {len(job['images'])} image(s) in '{P['name']}' using {len(refs)} reference(s):"}]
        for n in job["images"]:
            path = server.PROJECTS / pid / "Images" / n
            content.append({"type": "text", "text": str(path)})
            content.append({"type": "image", "data": preview(path), "mimeType": "image/png"})
        return {"content": content}
    if name == "add_reference":
        pid = find_project(a["project"])
        src = Path(a["file_path"]).expanduser()
        if not src.is_file():
            raise engine.EngineError(f"File not found: {src}")
        dst = server.PROJECTS / pid / "References" / src.name
        shutil.copy(src, dst)
        on = [r for r in server.project_full(pid)["refs"] if r["on"]]
        if len(on) > engine.MAX_REFS:
            server.update_project(pid, {"ref_toggle": {"name": dst.name, "on": False}})
            return text(f"Added {dst.name} (turned off: max 4 active references).")
        return text(f"Added {dst.name} as an active reference.")
    if name == "remove_background":
        return text("Saved " + engine.clean_file(Path(a["file_path"]).expanduser()))
    raise engine.EngineError(f"Unknown tool {name}")


def handle(msg):
    mid, method = msg.get("id"), msg.get("method")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": msg.get("params", {}).get("protocolVersion", PROTOCOL),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "stylelock", "version": __version__},
            "instructions": "Generate images that match the style of a StyleLock project's reference images. "
                            "Call list_projects first if you don't know the project name."}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        p = msg.get("params", {})
        try:
            res = call_tool(p.get("name"), p.get("arguments") or {})
        except engine.EngineError as e:
            res = {"content": [{"type": "text", "text": str(e)}], "isError": True}
        except Exception as e:
            res = {"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True}
        return {"jsonrpc": "2.0", "id": mid, "result": res}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if mid is None:                     # notifications (initialized, cancelled...)
        return None
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def run():
    # Windows pipes default to the ANSI code page (cp1252), which crashes on non-ASCII text.
    # Speak raw UTF-8 bytes on stdin/stdout and escape non-ASCII in JSON so it can never fail.
    if sys.stdin is None or sys.stdout is None:     # windowed .exe: attach to the inherited pipe handles
        import ctypes, msvcrt
        k = ctypes.windll.kernel32
        sys.stdin = open(msvcrt.open_osfhandle(k.GetStdHandle(-10), os.O_RDONLY), "rb", closefd=False)
        sys.stdout = open(msvcrt.open_osfhandle(k.GetStdHandle(-11), 0), "wb", closefd=False)
        if sys.stderr is None:
            sys.stderr = open(os.devnull, "w")
    inp = io.TextIOWrapper(getattr(sys.stdin, "buffer", sys.stdin), encoding="utf-8", errors="replace")
    out = getattr(sys.stdout, "buffer", sys.stdout)
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.stdout = sys.stderr              # nothing else may write to the protocol stream
    server.init_home()
    threading.Thread(target=server.worker, daemon=True).start()
    log(f"StyleLock MCP {__version__} ready ({server.HOME})")
    for line in inp:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        try:
            reply = handle(msg)
        except Exception as e:           # never let one bad request kill the server
            reply = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": str(e)}} if msg.get("id") is not None else None
        if reply is not None:
            out.write((json.dumps(reply, ensure_ascii=True) + "\n").encode("utf-8"))
            out.flush()

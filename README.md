# StyleLock

Desktop app that makes new images **in the same style as your own images**. Pick up to 4 reference images, describe what you want, get a matching image — optionally with a transparent background.

Each user connects **their own free Cloudflare account** (Workers AI, FLUX.2): 10,000 neurons/day ≈ 7 high-quality or ≈ 95 fast images per day. Keys are stored only on the user's computer.

## Install (Windows)
1. Download **StyleLock-Setup-x.y.z.exe** from [Releases](https://github.com/1alghamdi/StyleLock/releases/latest) and run it (no admin needed).
2. If Windows shows "Windows protected your PC": **More info → Run anyway** (not code-signed yet).
3. Open StyleLock → **Guide** for everything else. Projects live in `Documents\StyleLock` and survive updates/uninstall.

Releases are built by GitHub Actions (`.github/workflows/build.yml`): bump `__version__` in `stylelock/__init__.py` and push to main → PyInstaller + Inno Setup → installer attached to the release.

## Run (dev)
```
pip install -r requirements.txt
python main.py          # or double-click StyleLock.bat
```
Opens in its own window (pywebview / Edge WebView2). Falls back to an Edge/Chrome app window.

Data: `Documents/StyleLock/` → `Projects/<id>/{References,Images,project.json}`, `settings.json`, `usage.json` (override with `STYLELOCK_HOME`).

## Use it from Claude
StyleLock includes an MCP server, so Claude can generate images with your projects from a chat.
Settings → *Use StyleLock from Claude* → **Connect Claude**. StyleLock finds Claude Desktop and/or Claude Code on the computer and adds itself to them (no terminal). If neither is installed, it tells you to install Claude Desktop first. Then restart Claude Desktop.

Tools: `list_projects`, `create_project`, `generate_image`, `add_reference`, `remove_background`.

## Structure
- `main.py` — launcher (own window)
- `stylelock/engine.py` — Cloudflare calls, reference prep, transparent background
- `stylelock/server.py` — local API on 127.0.0.1, projects, background job queue, thumbnails, usage meter
- `ui/index.html` — the interface
- `stylelock/mcp_server.py` — MCP server for Claude (`main.py --mcp`)
- `cli.py` + `skill/SKILL.md` — command line and Claude skill
- `assets/` — logo and icon

See [ROADMAP.md](ROADMAP.md).

---
Developed by **Ali Alghamdi**.

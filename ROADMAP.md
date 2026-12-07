# StyleLock roadmap

## v0.1 (this commit) — working dev version
- [x] Generate with up to 4 reference images (Cloudflare FLUX.2 klein-9b / klein-4b / dev)
- [x] Style recipes (JSON): template + items, e.g. game creature icons with rarity frames
- [x] Transparent background with clean, de-whitened edges
- [x] Local web UI (generate, pick refs, upload refs, gallery, make transparent, use result as ref)
- [x] Claude skill

## v0.2 — general app
- [x] General-purpose UI (create, gallery, references library, saved styles, settings)
- [x] Own window (pywebview), no browser tab
- [x] Settings screen: Cloudflare keys saved locally + connection test
- [x] Data in Documents/StyleLock, metadata (prompt, seed, refs) per image

## v0.3 — projects
- [x] Projects: own references, images, settings and style note; home dashboard with covers
- [x] Project references ON by default (max 4 active), toggle per image, drag & drop anywhere
- [x] Background queue with live placeholders; feed grouped by batch; search; favorites
- [x] Lightbox: details, prev/next, reuse settings, copy prompt, add as reference, remove background, show in folder
- [x] Daily free-usage meter (local estimate)

## v0.4 — English + Claude
- [x] Whole app in English (LTR)
- [x] "Developed by Ali Alghamdi" (sidebar + About)
- [x] MCP server (`--mcp`): list/create projects, generate with project references, add reference, remove background
- [x] One-click "Connect to Claude Desktop" (edits its config with a backup) + Claude Code command

## Next
- [ ] Windows installer: one `StyleLock-Setup.exe` (PyInstaller + Inno Setup), Start-menu icon, no Python needed
- [ ] First-run wizard: explain Cloudflare, open sign-up, guide the user to make their own token, test it, save it locally (each user uses their own account)
- [ ] (user's list of improvements)

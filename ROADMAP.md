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

## Next
- [ ] Windows installer: one `StyleLock-Setup.exe` (PyInstaller + Inno Setup), Start-menu icon, no Python needed
- [ ] First-run wizard: explain Cloudflare, open sign-up, guide the user to make their own token, test it, save it locally (each user uses their own account)
- [ ] Projects: separate refs / recipes / outputs per project
- [ ] Daily usage meter (images left today)
- [ ] Claude integration: skill that calls the installed app
- [ ] (user's list of improvements)

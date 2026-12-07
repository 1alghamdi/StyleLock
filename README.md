# StyleLock

Make new images in the **same style** as your own images. Pick up to 4 reference images, describe what you want, get a matching image (optionally with a transparent background).

Runs on your own computer. Images are generated with **Cloudflare Workers AI (FLUX.2)** on **your own free Cloudflare account** (10,000 neurons/day ≈ 7 high-quality or ~95 draft images per day).

## Quick start (current dev version)
1. Install Python 3.10+ (tick "Add Python to PATH").
2. `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and fill `CF_ACCOUNT_ID` and `CF_API_TOKEN` (Cloudflare → My Profile → API Tokens → template **Workers AI**).
4. Double-click `StyleLock.bat` (or `python app.py`). The app opens in your browser at http://127.0.0.1:8765

Folders: `refs/` reference images · `frames/` optional frames · `out/` results. These hold your own files and are not tracked by git.

## Command line
```
python scripts/generate.py --prompt "..." --ref refs/a.png --ref refs/b.png --transparent --out out/x.png
python scripts/generate.py --recipe recipes/evotitans_creatures.json --creature Stegosaurus --ref refs/Triceratops.png --out out/Stegosaurus.png --size 512
python scripts/generate.py --only-clean out/x.png --out out/x_clear.png      # just remove a white background
```
Models: `klein-9b` (default, quality), `klein-4b` (cheap drafts), `dev` (strongest, cost grows with `--steps`).

## Claude skill
`skill/SKILL.md` lets Claude Code drive StyleLock from a chat.

## Roadmap
See [ROADMAP.md](ROADMAP.md).

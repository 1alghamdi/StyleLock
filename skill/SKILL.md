---
name: stylelock
description: Generate images with the user's StyleLock app (style-matched to a project's reference images, free via Cloudflare). Use when the user mentions StyleLock, asks for an image in one of their StyleLock projects, or asks for a new image "in the same style" as their project images.
---

# StyleLock

StyleLock is a desktop app on the user's computer. Each project has reference images (max 4 active) that set the style, a style note added to every prompt, and its generated images. Data: `Documents/StyleLock/` (`Projects/<id>/References`, `Projects/<id>/Images`, `app.json`, `settings.json`). Never print `settings.json` (it holds the Cloudflare token).

## Route 1 — StyleLock tools are available (Claude Desktop / Claude Code with the MCP connected)
Use the tools directly: `list_projects`, `create_project`, `generate_image`, `add_reference`, `remove_background`.

## Route 2 — cloud chat linked to the user's computer (remote device tools are present)
The device shell is a Linux VM on the user's computer; it only sees folders the user connected (mounted at `$HOME/mnt/<folder>`). Windows programs and paths in `app.json` don't run there.
1. Request folder access once for `~/Documents/StyleLock`. StyleLock keeps a Python copy of its engine there: `$HOME/mnt/StyleLock/engine/cli.py`. (An old source install without it: also request the app folder and find `cli.py` with `find $HOME/mnt -maxdepth 4 -name cli.py`.)
2. Run it with the data folder pointed at the mount (quote every part):
   `cd $HOME/mnt/StyleLock/engine && STYLELOCK_HOME=$HOME/mnt/StyleLock python3 cli.py ...`
   - list projects: `--list`
   - generate: `--project "<name>" [--create] [--count N] [--transparent] [--model klein-4b|klein-9b|dev] [--aspect 1:1|16:9|9:16|4:3|3:4] "<prompt in English>"`
   - add a reference first: add `--ref "<image path>"`
   - remove a white background: `--clean "<png path>"`
   Each saved image prints `SAVED <path>`. Use a long timeout (~170 s).
3. If the request to Cloudflare fails (proxy / exit 56): tell the user to add `api.cloudflare.com` in claude.ai Settings → Capabilities → Use the internet while making files → Allowed websites, then open a new chat.
4. Stage the saved PNG from `Documents\StyleLock\Projects\<id>\Images\` and send it to the user.

## Route 3 — neither is available
Say StyleLock is on the user's computer and this chat can't reach it. Offer: link this chat to the computer (open it in the Claude desktop app → "Link to this computer"), or use Claude Desktop where StyleLock is connected.

## Rules
- Write prompts in English (translate the user's words); keep the user's subject exactly.
- Each image spends the user's free daily Cloudflare quota (quality ≈ 7/day, fast ≈ 95/day). Don't generate more than asked; never retry silently.
- If the CLI says keys are missing or the daily limit is reached, tell the user plainly (Settings in StyleLock / resets 00:00 UTC).

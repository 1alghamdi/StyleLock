---
name: stylelock
description: Generate images with the user's StyleLock app (style-matched to a project's reference images, free via Cloudflare). Use when the user mentions StyleLock, asks for an image in one of their StyleLock projects, or asks for a new image "in the same style" as their project images.
---

# StyleLock

StyleLock is a desktop app on the user's computer. Each project has reference images (max 4 active) that set the style, a style note added to every prompt, and its generated images. Data: `Documents/StyleLock/` (`Projects/<id>/References`, `Projects/<id>/Images`, `app.json`, `settings.json`). Never print `settings.json` (it holds the Cloudflare token).

## Route 1 — StyleLock tools are available (Claude Desktop / Claude Code with the MCP connected)
Use the tools directly: `list_projects`, `create_project`, `generate_image`, `add_reference`, `remove_background`.

## Route 2 — cloud chat linked to the user's computer (a remote device shell tool is present)
1. Find the CLI: read `~/Documents/StyleLock/app.json` (on Windows `$USERPROFILE/Documents/StyleLock/app.json`). Its `cli` field is the command, e.g. `["C:\\...\\python.exe", "C:\\...\\cli.py"]` (or `["...\\StyleLock.exe", "--cli"]`). If the file is missing, StyleLock was never opened on this computer: ask the user to open it once.
2. Run it (quote every part):
   - list projects: `<cli> --list`
   - generate: `<cli> --project "<name>" --create "<prompt in English>" [--count N] [--transparent] [--model klein-4b|klein-9b|dev] [--aspect 1:1|16:9|9:16|4:3|3:4]`
   - add a reference first: add `--ref "<image path>"` to the generate command
   - remove a white background: `<cli> --clean "<png path>"`
   Each saved image prints a line `SAVED <path>`. Generation takes ~10–30 s per image; use a long timeout.
3. Bring each saved image into the chat (stage/copy the file from the computer) and show it to the user, with its path.

## Route 3 — neither is available
Say StyleLock is on the user's computer and this chat can't reach it. Offer: link this chat to the computer (open it in the Claude desktop app → "Link to this computer"), or use Claude Desktop where StyleLock is connected.

## Rules
- Write prompts in English (translate the user's words); keep the user's subject exactly.
- Each image spends the user's free daily Cloudflare quota (quality ≈ 7/day, fast ≈ 95/day). Don't generate more than asked; never retry silently.
- If the CLI says keys are missing or the daily limit is reached, tell the user plainly (Settings in StyleLock / resets 00:00 UTC).

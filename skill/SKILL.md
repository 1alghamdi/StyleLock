---
name: stylelock
description: Generate images that match the style of reference images, for free, through the user's StyleLock app (Cloudflare Workers AI FLUX.2). Use when the user asks for a new image, icon or illustration "in the same style" as images they have, or asks to remove a white background.
---

# StyleLock

Preferred: if the `stylelock` MCP tools are available (list_projects, generate_image ...), use them instead of the command line below.

StyleLock is installed on the user's computer. Its data lives in `Documents/StyleLock/`:
`Projects/<id>/` (each with `References/`, `Images/` + a .json per image, `project.json`), `settings.json` (Cloudflare keys — never print them).

## Generate
From the StyleLock folder:
```
python cli.py --list                                   # projects
python cli.py --project "<Project name>" "<prompt in English>" [--count 2] [--transparent] [--model klein-4b|klein-9b|dev] [--aspect 1:1|16:9|9:16|4:3|3:4] [--seed N]
```
- Uses the project's ACTIVE reference images (max 4), its style note and its settings, exactly like the app.
- `--create` makes the project if it does not exist. Add references by copying images into `Documents/StyleLock/Projects/<id>/References/`.
- `klein-9b` = quality (~7 free/day), `klein-4b` = cheap drafts (~95/day). Each image costs one.
- Remove a white background only: `python cli.py --clean <file.png>`

If it says the keys are missing, tell the user to open StyleLock → الإعدادات and connect Cloudflare.
After generating, open the PNG and check it before reporting. Do not regenerate silently; offer one more variant.

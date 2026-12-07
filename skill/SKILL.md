---
name: stylelock
description: Generate images with reference images (style matching) for free through Cloudflare Workers AI FLUX.2. Use when the user wants a new picture, icon or creature portrait that must match existing images, e.g. EVOTITANS creature icons with rarity frames.
---

# StyleLock (free image generation with reference images)

Generates PNG images through Cloudflare Workers AI (FLUX.2). Up to 4 reference images steer the style,
so new icons match the old ones. Free tier: 10,000 neurons/day (resets 00:00 UTC):
- `klein-9b` (default, best quality) ≈ 7 images/day at 1024×1024
- `klein-4b` (cheap) ≈ 95 images/day — use for drafts, then the final in klein-9b
- `dev` strongest, cost grows with `--steps`
Reference images cost a little extra. Never loop generations to "retry" without telling the user.

## Setup check (first use)
1. `.env` in this skill folder (or the working folder) must contain `CF_ACCOUNT_ID=` and `CF_API_TOKEN=`.
   If missing, ask the user for them (README.md explains how to get them free). Never print the token.
2. `pip install requests pillow` if imports fail.
3. Test without spending: `python scripts/generate.py --prompt test --out t.png --dry-run`

## Creature icons (same style every time)
Style lives in `recipes/evotitans_creatures.json` (template + rarity frame color + one description per creature).
Pick 2 finished icons as references (image 0 and image 1), best: one of the same rarity.

```
python scripts/generate.py --recipe recipes/evotitans_creatures.json --creature Stegosaurus \
  --ref refs/Triceratops.png --ref refs/Coelophysis.png --out out/Stegosaurus.png --size 512
```
- New creature: add it to `creatures` in the recipe (rarity + short visual description), then run.
- Several choices: `--variants 3` (each one costs). Keep the `seed` printed for the one the user likes.
- `--model klein-4b` for cheap drafts.
- Only if the art comes WITHOUT a frame: add `--frame frames/Common.png` (frame PNG with a transparent middle).

## Any other image
`python scripts/generate.py --prompt "<full prompt>" --ref a.png --ref b.png --out out/x.png`
In the prompt refer to references as "image 0", "image 1" ("style of image 0, subject of image 1").

## After generating
Open the PNG and look at it before reporting. Check: same outline weight, same framing, frame color matches
the rarity, white inside, no text. If one is off, say what and offer one new variant; don't regenerate silently.

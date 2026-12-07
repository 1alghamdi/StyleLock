#!/usr/bin/env python3
"""
StyleLock — image generator on Cloudflare Workers AI (FLUX.2) with REFERENCE IMAGES.
Free tier: 10,000 neurons/day (klein-4b ~95 images/day, klein-9b ~7/day at 1024x1024).

Usage examples:
  python generate.py --prompt "a cute red dragon" --out dragon.png
  python generate.py --recipe ../recipes/creature_icon.json --creature Stegosaurus \
         --ref refs/Triceratops.png --ref refs/Coelophysis.png --out out/Stegosaurus.png
  python generate.py --recipe ../recipes/creature_icon.json --creature Stegosaurus --variants 3 ...

Keys: put CF_ACCOUNT_ID and CF_API_TOKEN in a .env file (next to this script, in the
skill folder, or the current folder) or in environment variables.
"""
import argparse, base64, io, json, os, random, sys, time
from pathlib import Path

try:
    import requests
    from PIL import Image
except ImportError:
    sys.exit("Missing libraries. Run:  pip install requests pillow")

MODELS = {
    "klein-4b": "@cf/black-forest-labs/flux-2-klein-4b",   # cheapest, ~95 free images/day
    "klein-9b": "@cf/black-forest-labs/flux-2-klein-9b",   # better quality, ~7 free images/day
    "dev":      "@cf/black-forest-labs/flux-2-dev",        # strongest, cost grows with steps
}
MAX_REFS = 4
REF_MAX_SIDE = 511          # Cloudflare: every input image must be smaller than 512x512


def load_env():
    """Read KEY=VALUE lines from the first .env found (no extra library needed)."""
    here = Path(__file__).resolve().parent
    for p in [Path.cwd() / ".env", here / ".env", here.parent / ".env"]:
        if p.is_file():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            return p
    return None


def prep_ref(path):
    """Open a reference, flatten transparency on white, shrink below 512px, return PNG bytes."""
    img = Image.open(path)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        bg.alpha_composite(img)
        img = bg
    img = img.convert("RGB")
    img.thumbnail((REF_MAX_SIDE, REF_MAX_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def build_prompt(args):
    if not args.recipe:
        if not args.prompt:
            sys.exit("Give --prompt, or --recipe with --creature.")
        return args.prompt
    recipe = json.loads(Path(args.recipe).read_text(encoding="utf-8"))
    name = args.creature
    if not name:
        sys.exit("--recipe needs --creature <Name>")
    entry = recipe.get("creatures", {}).get(name)
    desc = args.prompt or (entry or {}).get("description")
    if not desc:
        sys.exit(f"No description for '{name}' in the recipe. Add it there or pass --prompt.")
    rarity = args.rarity or (entry or {}).get("rarity", "Common")
    frame = recipe.get("frames", {}).get(rarity, "grey")
    return recipe["template"].format(name=name, description=desc, frame=frame, rarity=rarity)


def call_cloudflare(model_id, prompt, refs, width, height, seed, steps):
    acc, tok = os.environ.get("CF_ACCOUNT_ID"), os.environ.get("CF_API_TOKEN")
    if not acc or not tok:
        sys.exit("Missing CF_ACCOUNT_ID / CF_API_TOKEN. Put them in a .env file (see README).")
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model_id}"
    form = {"prompt": (None, prompt), "width": (None, str(width)), "height": (None, str(height))}
    if seed is not None:
        form["seed"] = (None, str(seed))
    if steps:
        form["steps"] = (None, str(steps))
    for i, data in enumerate(refs):
        form[f"input_image_{i}"] = (f"ref{i}.png", data, "image/png")
    r = requests.post(url, headers={"Authorization": f"Bearer {tok}"}, files=form, timeout=180)
    try:
        js = r.json()
    except ValueError:
        sys.exit(f"Cloudflare HTTP {r.status_code}: {r.text[:500]}")
    if not r.ok or not js.get("success", True):
        sys.exit(f"Cloudflare error {r.status_code}: {json.dumps(js.get('errors', js))[:800]}")
    img_b64 = (js.get("result") or {}).get("image") or js.get("image")
    if not img_b64:
        sys.exit(f"No image in response: {str(js)[:500]}")
    return base64.b64decode(img_b64)


def make_transparent(img, tol=38):
    """Turn the white background (outside and inside the frame) transparent.
    Flood-fills from the image corners and from the first white area found inside the frame,
    so whites inside the creature (eyes, teeth) stay because the dark outline encloses them."""
    from PIL import ImageDraw
    rgb = img.convert("RGB")
    W, H = rgb.size
    KEY = (255, 0, 255)
    def is_white(p): return p[0] > 225 and p[1] > 225 and p[2] > 225
    seeds = []
    for (x0, y0, dx, dy) in [(0, 0, 1, 1), (W - 1, 0, -1, 1), (0, H - 1, 1, -1), (W - 1, H - 1, -1, -1)]:
        x, y, stage = x0, y0, 0          # stage 0: outside white, 1: frame line, 2: inside white
        while 0 <= x < W and 0 <= y < H and stage < 3:
            w = is_white(rgb.getpixel((x, y)))
            if stage == 0 and w: seeds.append((x, y)); stage = 0.5
            elif stage in (0, 0.5) and not w: stage = 1
            elif stage == 1 and w: seeds.append((x, y)); stage = 3
            x += dx; y += dy
    for (x, y, d) in [(W // 2, 0, (0, 1)), (W // 2, H - 1, (0, -1)), (0, H // 2, (1, 0)), (W - 1, H // 2, (-1, 0))]:
        stage = 0                        # also from each side's middle (inside the frame)
        while 0 <= x < W and 0 <= y < H and stage < 2:
            w = is_white(rgb.getpixel((x, y)))
            if stage == 0 and not w: stage = 1
            elif stage == 1 and w: seeds.append((x, y)); stage = 2
            x += d[0]; y += d[1]
    for s in seeds:
        if rgb.getpixel(s) != KEY:
            ImageDraw.floodfill(rgb, s, KEY, thresh=tol)
    # 1) hard mask of the background
    from PIL import ImageFilter
    W2, H2 = W, H
    ok = rgb.load()
    mask = Image.new("L", (W, H), 0)          # 255 = background
    mp = mask.load()
    for yy in range(H):
        for xx in range(W):
            if ok[xx, yy] == KEY:
                mp[xx, yy] = 255
    # 2) edge band: pixels next to the background keep a soft, de-whitened edge (no white halo)
    band = mask.filter(ImageFilter.MaxFilter(7))
    bp = band.load()
    src = img.convert("RGBA")
    sp = src.load()
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    op = out.load()
    for yy in range(H):
        for xx in range(W):
            if mp[xx, yy]:
                continue
            r, g, b, a0 = sp[xx, yy]
            if bp[xx, yy]:
                # colour-to-alpha against white: how far is this pixel from white?
                a = max(255 - r, 255 - g, 255 - b) / 255.0
                if a <= 0.02:
                    continue
                a = min(1.0, a * 1.15)           # keep the dark outline solid
                inv = 1.0 / a
                r = max(0, min(255, int(round((r - 255 * (1 - a)) * inv))))
                g = max(0, min(255, int(round((g - 255 * (1 - a)) * inv))))
                b = max(0, min(255, int(round((b - 255 * (1 - a)) * inv))))
                op[xx, yy] = (r, g, b, int(round(a * a0)))
            else:
                op[xx, yy] = (r, g, b, a0)
    return out


def finish(png_bytes, out, frame, size, inner, transparent=False):
    img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    if transparent and not frame:
        img = make_transparent(img)
    if frame:
        fr = Image.open(frame).convert("RGBA")
        S = fr.size[0]
        canvas = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        box = int(S * inner)
        art = img.resize((box, box), Image.LANCZOS)
        off = (S - box) // 2
        canvas.alpha_composite(art, (off, off))
        canvas.alpha_composite(fr)
        img = canvas
        if transparent:
            img = make_transparent(img)
    if size:
        img = img.resize((size, size), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")
    return out


def main():
    ap = argparse.ArgumentParser(description="StyleLock image generator (Cloudflare FLUX.2, free tier)")
    ap.add_argument("--prompt", help="Full prompt, or the creature description when used with --recipe")
    ap.add_argument("--recipe", help="Style recipe JSON (keeps every image in the same style)")
    ap.add_argument("--creature", help="Creature name inside the recipe")
    ap.add_argument("--rarity", help="Override rarity (Common/Rare/Epic/Legendary/Exotic)")
    ap.add_argument("--ref", action="append", default=[], help="Reference image (up to 4). Repeat the flag.")
    ap.add_argument("--model", default="klein-9b", choices=MODELS.keys())
    ap.add_argument("--width", type=int, default=1024)
    ap.add_argument("--height", type=int, default=1024)
    ap.add_argument("--steps", type=int, help="Only for --model dev (more steps = better, costs more)")
    ap.add_argument("--seed", type=int, help="Same seed + same prompt = same image")
    ap.add_argument("--variants", type=int, default=1, help="How many versions to make (each costs credits)")
    ap.add_argument("--frame", help="Optional PNG frame to put on top (e.g. Common.png)")
    ap.add_argument("--inner", type=float, default=0.9, help="Art size inside the frame (0-1)")
    ap.add_argument("--size", type=int, help="Final square size, e.g. 512")
    ap.add_argument("--out", required=True, help="Output PNG path (variants get _1, _2 ...)")
    ap.add_argument("--transparent", action="store_true", help="Remove the white background (PNG with transparency)")
    ap.add_argument("--only-clean", help="Just make an existing PNG transparent (no API call) and save to --out")
    ap.add_argument("--dry-run", action="store_true", help="Show what would be sent, no API call")
    args = ap.parse_args()

    if args.only_clean:
        img = make_transparent(Image.open(args.only_clean).convert("RGBA"))
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        img.save(args.out, "PNG"); print(f"SAVED {args.out} (transparent)"); return

    envfile = load_env()
    if len(args.ref) > MAX_REFS:
        sys.exit(f"Max {MAX_REFS} reference images.")
    refs = [prep_ref(p) for p in args.ref]
    prompt = build_prompt(args)
    model_id = MODELS[args.model]

    if args.dry_run:
        print(json.dumps({"model": model_id, "prompt": prompt, "refs": args.ref,
                          "ref_sizes": [Image.open(io.BytesIO(r)).size for r in refs],
                          "env_file": str(envfile) if envfile else None}, indent=2, ensure_ascii=False))
        return

    out = Path(args.out)
    for i in range(args.variants):
        seed = args.seed if args.seed is not None else random.randint(1, 2**31 - 1)
        target = out if args.variants == 1 else out.with_name(f"{out.stem}_{i+1}{out.suffix}")
        t = time.time()
        data = call_cloudflare(model_id, prompt, refs, args.width, args.height, seed, args.steps)
        finish(data, target, args.frame, args.size, args.inner, args.transparent)
        print(f"SAVED {target}  (seed {seed}, {time.time()-t:.1f}s, {args.model})")


if __name__ == "__main__":
    main()

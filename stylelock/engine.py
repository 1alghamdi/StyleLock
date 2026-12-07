"""StyleLock engine: Cloudflare Workers AI (FLUX.2) generation with reference images + background removal."""
import base64, io, json, random, time
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter

API = "https://api.cloudflare.com/client/v4"
MODELS = {
    "klein-9b": {"id": "@cf/black-forest-labs/flux-2-klein-9b", "label": "Quality", "free_per_day": 7},
    "klein-4b": {"id": "@cf/black-forest-labs/flux-2-klein-4b", "label": "Fast", "free_per_day": 95},
    "dev":      {"id": "@cf/black-forest-labs/flux-2-dev",      "label": "Max",        "free_per_day": 20},
}
ASPECTS = {"1:1": (1024, 1024), "16:9": (1280, 720), "9:16": (720, 1280), "4:3": (1152, 864), "3:4": (864, 1152)}
MAX_REFS = 4
REF_MAX_SIDE = 511          # Cloudflare: every input image must be smaller than 512x512
STYLE_LOCK_PREFIX = ("Match the exact art style of the reference images: same rendering technique, line weight, "
                     "shading, color palette, level of detail, framing and background. New subject: ")


class EngineError(Exception):
    pass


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


def _cf_error(r):
    try:
        js = r.json()
        msgs = "; ".join(e.get("message", "") for e in js.get("errors", [])) or str(js)[:300]
    except ValueError:
        msgs = r.text[:300]
    if r.status_code in (401, 403):
        return EngineError("The token is wrong or has no Workers AI permission. Check Settings. (" + msgs + ")")
    if r.status_code == 429 or "neuron" in msgs.lower() or "limit" in msgs.lower():
        return EngineError("Daily free limit reached. It resets at 00:00 UTC. (" + msgs + ")")
    return EngineError(f"Cloudflare {r.status_code}: {msgs}")


def call_cloudflare(account, token, model_key, prompt, refs, width, height, seed=None, steps=None):
    if not account or not token:
        raise EngineError("Add your Account ID and API Token in Settings first.")
    url = f"{API}/accounts/{account}/ai/run/{MODELS[model_key]['id']}"
    form = {"prompt": (None, prompt), "width": (None, str(width)), "height": (None, str(height))}
    if seed is not None:
        form["seed"] = (None, str(seed))
    if steps:
        form["steps"] = (None, str(steps))
    for i, data in enumerate(refs):
        form[f"input_image_{i}"] = (f"ref{i}.png", data, "image/png")
    try:
        r = requests.post(url, headers={"Authorization": f"Bearer {token}"}, files=form, timeout=180)
    except requests.RequestException as e:
        raise EngineError(f"Could not reach Cloudflare: {e}")
    if not r.ok:
        raise _cf_error(r)
    js = r.json()
    img_b64 = (js.get("result") or {}).get("image") or js.get("image")
    if not img_b64:
        raise EngineError(f"No image returned: {str(js)[:300]}")
    return base64.b64decode(img_b64)


def verify(account, token):
    """Check the token works for Workers AI on this account."""
    if not account or not token:
        return False, "Account ID or Token is missing"
    try:
        r = requests.get(f"{API}/accounts/{account}/ai/models/search", params={"per_page": 1},
                         headers={"Authorization": f"Bearer {token}"}, timeout=20)
    except requests.RequestException as e:
        return False, f"Could not connect: {e}"
    if r.ok:
        return True, "Connected — your account works"
    return False, str(_cf_error(r))


def make_transparent(img, tol=38):
    """Turn the white background (outside and inside the frame) transparent.
    Flood-fills from the image corners and from the first white area found inside the frame,
    so whites inside the subject (eyes, highlights) stay when an outline encloses them."""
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



def generate(account, token, prompt, ref_paths=(), model="klein-9b", aspect="1:1", variants=1,
             transparent=False, seed=None, steps=None, lock_style=True, out_dir=None, name="image"):
    """Generate images. Returns list of dicts {path, seed, seconds}."""
    if model not in MODELS:
        raise EngineError("Unknown model")
    ref_paths = list(ref_paths)[:MAX_REFS]
    refs = [prep_ref(p) for p in ref_paths]
    full = (STYLE_LOCK_PREFIX + prompt) if (refs and lock_style) else prompt
    w, h = ASPECTS.get(aspect, ASPECTS["1:1"])
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for i in range(max(1, int(variants))):
        s = seed if seed is not None else random.randint(1, 2**31 - 1)
        t = time.time()
        data = call_cloudflare(account, token, model, full, refs, w, h, s, steps)
        img = Image.open(io.BytesIO(data)).convert("RGBA")
        if transparent:
            img = make_transparent(img)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = out_dir / f"{name}_{stamp}_{i+1}.png"
        k = 2
        while path.exists():
            path = out_dir / f"{name}_{stamp}_{i+1}-{k}.png"; k += 1
        img.save(path, "PNG")
        meta = {"prompt": prompt, "model": model, "aspect": aspect, "seed": s, "refs": [Path(p).name for p in ref_paths],
                "transparent": transparent}
        path.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        results.append({"path": str(path), "seed": s, "seconds": round(time.time() - t, 1)})
    return results


def clean_file(src, dst=None):
    img = make_transparent(Image.open(src).convert("RGBA"))
    dst = Path(dst or Path(src).with_name(Path(src).stem + "_clear.png"))
    img.save(dst, "PNG")
    return str(dst)

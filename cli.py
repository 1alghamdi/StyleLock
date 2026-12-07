"""StyleLock command line (used by the Claude skill).
  python cli.py "a red dragon head, sticker style" --ref References/a.png --transparent --count 2
Keys come from the app's settings (Documents/StyleLock/settings.json)."""
import argparse, json, sys
from stylelock import engine
from stylelock.server import init_home, SETTINGS, DIRS, jload

def main():
    ap = argparse.ArgumentParser(description="StyleLock CLI")
    ap.add_argument("prompt", nargs="?")
    ap.add_argument("--ref", action="append", default=[], help="reference image (up to 4)")
    ap.add_argument("--model", default=None, choices=list(engine.MODELS))
    ap.add_argument("--aspect", default=None, choices=list(engine.ASPECTS))
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--transparent", action="store_true")
    ap.add_argument("--no-lock", action="store_true", help="don't force the reference style")
    ap.add_argument("--clean", help="only remove the white background of this file")
    ap.add_argument("--name", default=None)
    a = ap.parse_args()
    init_home()
    if a.clean:
        print("SAVED", engine.clean_file(a.clean)); return
    if not a.prompt:
        sys.exit("give a prompt")
    s = jload(SETTINGS, {})
    try:
        res = engine.generate(s.get("account_id"), s.get("api_token"), a.prompt, a.ref,
                              model=a.model or s.get("model", "klein-9b"), aspect=a.aspect or s.get("aspect", "1:1"),
                              variants=a.count, transparent=a.transparent, seed=a.seed, lock_style=not a.no_lock,
                              out_dir=DIRS["out"], name=a.name or "image")
    except engine.EngineError as e:
        sys.exit(str(e))
    for r in res:
        print("SAVED", r["path"], f"(seed {r['seed']}, {r['seconds']}s)")

if __name__ == "__main__":
    main()

"""StyleLock command line (used by the Claude skill).
  python cli.py --project "Game Icons" "a red dragon head, sticker style" [--count 2] [--transparent]
Uses the project's active reference images and style note, like the app. Keys come from the app's settings."""
import argparse, sys, time
from stylelock import server, engine


def find_project(name, create):
    for p in server.list_projects():
        if p["name"].lower() == name.lower() or p["id"] == name:
            return p["id"]
    if create:
        return server.new_project(name)
    sys.exit(f"No project '{name}'. Existing: " + ", ".join(p["name"] for p in server.list_projects()))


def main():
    ap = argparse.ArgumentParser(description="StyleLock CLI")
    ap.add_argument("prompt", nargs="?")
    ap.add_argument("--project", default="Claude")
    ap.add_argument("--create", action="store_true", help="create the project if missing")
    ap.add_argument("--list", action="store_true", help="list projects")
    ap.add_argument("--model", choices=list(engine.MODELS))
    ap.add_argument("--aspect", choices=list(engine.ASPECTS))
    ap.add_argument("--count", type=int)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--transparent", action="store_true")
    ap.add_argument("--clean", help="only remove the white background of this file")
    ap.add_argument("--ref", action="append", default=[], help="add this image file to the project's references first")
    a = ap.parse_args()
    server.init_home()
    if a.list:
        for p in server.list_projects():
            print(f"{p['name']}  ({p['images']} images, {p['refs']} refs)  {server.PROJECTS / p['id']}")
        return
    if a.clean:
        print("SAVED", engine.clean_file(a.clean)); return
    if not a.prompt:
        sys.exit("give a prompt")
    pid = find_project(a.project, a.create or a.project == "Claude")
    import shutil
    for f in a.ref:
        shutil.copy(f, server.PROJECTS / pid / "References")
    P = server.project_full(pid)
    pr = P.get("prefs", {})
    refs = [r["name"] for r in P["refs"] if r["on"]][:4]
    threading_job = server.submit_job(pid, {"prompt": a.prompt, "refs": refs, "model": a.model or pr.get("model", "klein-9b"),
                                            "aspect": a.aspect or pr.get("aspect", "1:1"), "count": a.count or pr.get("count", 1),
                                            "transparent": a.transparent or pr.get("transparent", False),
                                            "lock": pr.get("lock", True), "seed": a.seed})
    import threading
    threading.Thread(target=server.worker, daemon=True).start()
    while threading_job["status"] in ("queued", "running"):
        time.sleep(0.5)
    if threading_job["status"] == "error":
        sys.exit(threading_job["error"])
    for n in threading_job["images"]:
        print("SAVED", server.PROJECTS / pid / "Images" / n)


if __name__ == "__main__":
    main()

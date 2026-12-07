#!/usr/bin/env python3
"""StyleLock — local UI for generate.py. Run: python app.py  (opens http://127.0.0.1:8765)"""
import base64, json, os, re, shutil, subprocess, sys, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent
GEN = ROOT / "scripts" / "generate.py"
RECIPE = ROOT / "recipes" / "evotitans_creatures.json"
DIRS = {"refs": ROOT / "refs", "out": ROOT / "out", "frames": ROOT / "frames"}
for d in DIRS.values():
    d.mkdir(exist_ok=True)
PORT = 8765
SAFE = re.compile(r"^[\w\- .()]+\.(png|jpg|jpeg|webp)$", re.I)


def pngs(folder, newest_first=False):
    files = [p for p in DIRS[folder].iterdir() if p.is_file() and SAFE.match(p.name)]
    files.sort(key=(lambda p: -p.stat().st_mtime) if newest_first else (lambda p: p.name.lower()))
    return [p.name for p in files]


def recipe():
    return json.loads(RECIPE.read_text(encoding="utf-8"))


def run_gen(args):
    cmd = [sys.executable, str(GEN)] + args
    p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = (p.stdout + "\n" + p.stderr).strip()
    saved = [Path(m).name for m in re.findall(r"SAVED (\S+)", p.stdout)]
    return p.returncode == 0, saved, log


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (json.dumps(body, ensure_ascii=False) if ctype == "application/json" else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if "text" in ctype or "json" in ctype else ""))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/":
            return self.send(200, PAGE, "text/html")
        if path == "/api/state":
            r = recipe()
            return self.send(200, {"creatures": r.get("creatures", {}), "frames": r.get("frames", {}),
                                   "refs": pngs("refs"), "out": pngs("out", True),
                                   "keys": (ROOT / ".env").is_file()})
        if path.startswith("/asset/") and SAFE.match(path[7:]):
            f = ROOT / "assets" / path[7:]
            if f.is_file():
                return self.send(200, f.read_bytes(), "image/png")
        m = re.match(r"^/file/(refs|out|frames)/(.+)$", path)
        if m and SAFE.match(m.group(2)):
            f = DIRS[m.group(1)] / m.group(2)
            if f.is_file():
                return self.send(200, f.read_bytes(), "image/png")
        self.send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            b = self.body()
        except Exception:
            return self.send(400, {"ok": False, "log": "bad request"})
        if path == "/api/generate":
            name = re.sub(r"[^\w\-]", "_", b.get("creature") or "image")[:60]
            refs = [r for r in b.get("refs", []) if SAFE.match(r)][:4]
            args = ["--model", b.get("model", "klein-9b"), "--variants", str(max(1, min(4, int(b.get("variants", 1))))),
                    "--size", "512"]
            if b.get("mode") == "free":
                if not b.get("prompt"):
                    return self.send(400, {"ok": False, "log": "اكتب وصف الصورة"})
                args += ["--prompt", b["prompt"]]
            else:
                args += ["--recipe", str(RECIPE), "--creature", b.get("creature", "")]
                if b.get("description"):
                    args += ["--prompt", b["description"]]
                if b.get("rarity"):
                    args += ["--rarity", b["rarity"]]
            for r in refs:
                args += ["--ref", str(DIRS["refs"] / r)]
            if b.get("transparent"):
                args += ["--transparent"]
            n = 1
            while (DIRS["out"] / f"{name}_{n}.png").exists() or (DIRS["out"] / f"{name}_{n}_1.png").exists():
                n += 1
            args += ["--out", str(DIRS["out"] / f"{name}_{n}.png")]
            ok, saved, log = run_gen(args)
            return self.send(200, {"ok": ok, "saved": saved, "log": log})
        if path == "/api/clean":
            f = b.get("file", "")
            if not SAFE.match(f):
                return self.send(400, {"ok": False})
            src = DIRS["out"] / f
            dst = DIRS["out"] / (Path(f).stem + "_clear.png")
            ok, saved, log = run_gen(["--only-clean", str(src), "--out", str(dst)])
            return self.send(200, {"ok": ok, "saved": saved, "log": log})
        if path == "/api/to_ref":
            f = b.get("file", "")
            new = re.sub(r"[^\w\-]", "_", b.get("name") or Path(f).stem) + ".png"
            if SAFE.match(f) and (DIRS["out"] / f).is_file():
                shutil.copy(DIRS["out"] / f, DIRS["refs"] / new)
                return self.send(200, {"ok": True, "name": new})
            return self.send(400, {"ok": False})
        if path == "/api/delete":
            f, folder = b.get("file", ""), b.get("folder", "out")
            if folder in ("out", "refs") and SAFE.match(f) and (DIRS[folder] / f).is_file():
                (DIRS[folder] / f).unlink()
                return self.send(200, {"ok": True})
            return self.send(400, {"ok": False})
        if path == "/api/upload_ref":
            name = re.sub(r"[^\w\-]", "_", Path(b.get("name", "ref")).stem) + ".png"
            data = b.get("data", "").split(",")[-1]
            (DIRS["refs"] / name).write_bytes(base64.b64decode(data))
            return self.send(200, {"ok": True, "name": name})
        if path == "/api/save_creature":
            r = recipe()
            nm = (b.get("name") or "").strip()
            if not nm:
                return self.send(400, {"ok": False})
            r.setdefault("creatures", {})[nm] = {"rarity": b.get("rarity", "Common"), "description": b.get("description", "")}
            RECIPE.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
            return self.send(200, {"ok": True})
        self.send(404, {"ok": False})


PAGE = r"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>StyleLock</title>
<style>
:root{--bg:#0D0F1A;--panel:#161A2E;--line:#2A3052;--gold:#8B5CF6;--ember:#4F46E5;--bone:#EEF0FF;--teal:#06B6D4;--mut:#9AA0C3}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--bone);font:15px/1.5 system-ui,Segoe UI,Tahoma,sans-serif}
header{display:flex;align-items:center;gap:12px;padding:14px 20px;border-bottom:1px solid var(--line)}
header b{font-size:20px;letter-spacing:.5px;color:#fff}header span{color:var(--mut)}
main{display:grid;grid-template-columns:380px 1fr;gap:16px;padding:16px}
@media(max-width:900px){main{grid-template-columns:1fr}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px}
h3{margin:0 0 10px;color:#c4b5fd;font-size:15px}label{display:block;margin:10px 0 4px;color:var(--mut);font-size:13px}
select,textarea,input[type=text]{width:100%;background:#0F1222;color:var(--bone);border:1px solid var(--line);border-radius:8px;padding:8px;font:inherit}
textarea{min-height:70px;resize:vertical}
.tabs{display:flex;gap:6px;margin-bottom:6px}.tabs button{flex:1}
button{background:#232945;color:var(--bone);border:1px solid #333a62;border-radius:8px;padding:8px 10px;font:inherit;cursor:pointer}
button.on,button.main{background:linear-gradient(135deg,#7C3AED,#4F46E5 60%,#06B6D4);color:#fff;border-color:#6d4ee8;font-weight:700}
button.main{width:100%;padding:12px;font-size:16px;margin-top:12px}button:disabled{opacity:.5;cursor:wait}
.refs{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}
.ref{position:relative;border:2px solid transparent;border-radius:8px;cursor:pointer;background:#fff1}
.ref img{width:100%;display:block;border-radius:6px}.ref.sel{border-color:var(--gold)}
.ref i{position:absolute;top:2px;left:4px;font-style:normal;background:var(--gold);color:#fff;border-radius:9px;padding:0 6px;font-size:12px}
.row{display:flex;gap:8px;align-items:center}.row>*{flex:1}
.check{display:flex;gap:8px;align-items:center;margin-top:10px}
.gal{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px}
.item{background:#0F1222;border:1px solid var(--line);border-radius:10px;padding:8px}
.item img{width:100%;border-radius:8px;display:block;background:repeating-conic-gradient(#2a2a2a 0 25%,#3a3a3a 0 50%) 0/16px 16px}
.item .n{font-size:12px;color:var(--mut);margin:6px 0;word-break:break-all}.item .row button{font-size:12px;padding:5px}
#log{white-space:pre-wrap;font:12px monospace;color:var(--mut);max-height:140px;overflow:auto;margin-top:10px}
.warn{color:#ff8a6a}.hint{color:var(--mut);font-size:12px}
</style></head><body>
<header><img src="/asset/logo_512.png" width="34" height="34" style="border-radius:8px"><b>StyleLock</b><span>صور جديدة بنفس أسلوب صورك · Cloudflare FLUX.2</span></header>
<main>
<section class="card">
  <div class="tabs"><button id="tCre" class="on">وحش</button><button id="tFree">صورة حرة</button></div>
  <div id="creBox">
    <label>الوحش</label><select id="cre"></select>
    <label>الندرة (لون الإطار)</label><select id="rar"></select>
    <label>الوصف (تقدر تعدله)</label><textarea id="desc"></textarea>
    <div class="row" style="margin-top:6px"><button id="saveCre">حفظ الوصف</button><button id="newCre">+ وحش جديد</button></div>
  </div>
  <div id="freeBox" style="display:none"><label>وصف الصورة (بالإنجليزي أفضل)</label><textarea id="prompt" placeholder="مثال: style of image 0, a golden egg icon..."></textarea></div>
  <label>الصور المرجعية (اختر لين 4)</label><div class="refs" id="refs"></div>
  <div class="row" style="margin-top:6px"><button id="up">+ رفع مرجع</button><input type="file" id="file" accept="image/*" hidden></div>
  <div class="row"><div><label>النموذج</label><select id="model">
    <option value="klein-9b">klein-9b · جودة (~7 يومياً)</option><option value="klein-4b">klein-4b · تجارب (~95 يومياً)</option><option value="dev">dev · الأقوى</option></select></div>
    <div><label>عدد النسخ</label><select id="var"><option>1</option><option>2</option><option>3</option><option>4</option></select></div></div>
  <div class="check"><input type="checkbox" id="tr" checked><span>خلفية شفافة</span></div>
  <button class="main" id="go">توليد</button>
  <div id="log"></div>
</section>
<section class="card"><h3>النتائج (مجلد out)</h3><div class="gal" id="gal"></div></section>
</main>
<script>
let S={},sel=[],mode="cre";
const $=id=>document.getElementById(id);
async function api(p,b){const r=await fetch(p,b?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)}:{});return r.json()}
async function load(keep){S=await api("/api/state");
 if(!S.keys)$("log").innerHTML='<span class="warn">ملف .env غير موجود: حط CF_ACCOUNT_ID و CF_API_TOKEN</span>';
 const c=$("cre"),cur=c.value;c.innerHTML="";Object.keys(S.creatures).forEach(n=>c.add(new Option(n,n)));if(keep&&cur)c.value=cur;
 const r=$("rar");if(!r.options.length)Object.keys(S.frames).forEach(n=>r.add(new Option(n,n)));
 if(!keep)fillCre();drawRefs();drawGal()}
function fillCre(){const e=S.creatures[$("cre").value]||{};$("desc").value=e.description||"";$("rar").value=e.rarity||"Common";
 if(!sel.length){sel=S.refs.filter(n=>/Triceratops|Coelophysis/.test(n)).slice(0,2)}drawRefs()}
function drawRefs(){$("refs").innerHTML="";S.refs.forEach(n=>{const d=document.createElement("div");const k=sel.indexOf(n);
 d.className="ref"+(k>=0?" sel":"");d.title=n;d.innerHTML=`<img src="/file/refs/${encodeURIComponent(n)}?${Date.now()}">`+(k>=0?`<i>${k}</i>`:"");
 d.onclick=()=>{k>=0?sel.splice(k,1):(sel.length<4&&sel.push(n));drawRefs()};$("refs").appendChild(d)})}
function drawGal(){$("gal").innerHTML="";S.out.forEach(n=>{const d=document.createElement("div");d.className="item";
 d.innerHTML=`<a href="/file/out/${encodeURIComponent(n)}" target="_blank"><img src="/file/out/${encodeURIComponent(n)}?${Date.now()}"></a><div class="n">${n}</div>
 <div class="row"><button data-a="ref">مرجع</button><button data-a="clean">شفاف</button><button data-a="del">حذف</button></div>`;
 d.querySelectorAll("button").forEach(b=>b.onclick=async()=>{const a=b.dataset.a;
  if(a=="ref"){const nm=prompt("اسم المرجع:",n.replace(/_\d+(_\d+)?\.png$/,""));if(nm){await api("/api/to_ref",{file:n,name:nm});load(true)}}
  if(a=="clean"){b.disabled=true;const r=await api("/api/clean",{file:n});$("log").textContent=r.log;load(true)}
  if(a=="del"&&confirm("حذف "+n+"؟")){await api("/api/delete",{file:n,folder:"out"});load(true)}});$("gal").appendChild(d)})}
$("cre").onchange=fillCre;
$("tCre").onclick=()=>{mode="cre";$("tCre").className="on";$("tFree").className="";$("creBox").style.display="";$("freeBox").style.display="none"};
$("tFree").onclick=()=>{mode="free";$("tFree").className="on";$("tCre").className="";$("creBox").style.display="none";$("freeBox").style.display=""};
$("saveCre").onclick=async()=>{await api("/api/save_creature",{name:$("cre").value,rarity:$("rar").value,description:$("desc").value});$("log").textContent="تم حفظ الوصف"};
$("newCre").onclick=async()=>{const n=prompt("اسم الوحش بالإنجليزي:");if(!n)return;const d=prompt("وصف شكله بالإنجليزي:")||"";
 await api("/api/save_creature",{name:n,rarity:$("rar").value,description:d});await load(true);$("cre").value=n;fillCre()};
$("up").onclick=()=>$("file").click();
$("file").onchange=e=>{const f=e.target.files[0];if(!f)return;const r=new FileReader();r.onload=async()=>{await api("/api/upload_ref",{name:f.name,data:r.result});load(true)};r.readAsDataURL(f)};
$("go").onclick=async()=>{const b=$("go");b.disabled=true;b.textContent="جاري التوليد...";$("log").textContent="";
 const r=await api("/api/generate",{mode:mode=="free"?"free":"cre",creature:mode=="free"?"image":$("cre").value,rarity:$("rar").value,
  description:$("desc").value,prompt:$("prompt").value,refs:sel,model:$("model").value,variants:$("var").value,transparent:$("tr").checked});
 $("log").textContent=r.ok?("تم: "+r.saved.join(", ")):r.log;b.disabled=false;b.textContent="توليد";load(true)};
load();
</script></body></html>"""


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    url = f"http://127.0.0.1:{PORT}"
    print(f"StyleLock: {url}  (اقفل النافذة لإيقافه)")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    srv.serve_forever()

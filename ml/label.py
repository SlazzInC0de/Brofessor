"""
Label lecture-slide figures in the browser, one key per figure.

    python ml/label.py            then open http://localhost:8765

Keys: 1 diagram  2 illustration  3 plot  4 photo  5 text  6 decor   Enter = accept the suggestion
      S = skip (not a real figure / can't tell)   Backspace = undo
Suggestions come from ml/data/slides/preds.csv (python ml/prelabel.py --run <run>), if present.
Labels are saved to ml/data/slides/labels.csv after every key, so stop and resume any time.
Figures are shown round-robin across files, so every deck gets labels early.
"""
from __future__ import annotations
import json, random
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from common import CLASSES, SLIDES, read_csv, write_csv, split_of

PORT = 8765
HELP = {
    "diagram": "boxes, arrows, trees, graphs, tables, flowcharts, block diagrams, arrays, timelines",
    "illustration": "organic or physical drawings: anatomy, cells, apparatus, circuits drawn as pictures, maps",
    "plot": "charts of numbers: line, bar, scatter, pie, histogram",
    "photo": "photographs, screenshots of apps or real objects",
    "text": "screenshots of code, equations, text or pseudocode",
    "decor": "logos, icons, banners, clip art, backgrounds",
}


def order() -> list[dict]:
    rows = read_csv(SLIDES / "manifest.csv")
    preds = {r["id"]: r for r in read_csv(SLIDES / "preds.csv")}
    by_src: dict[str, list[dict]] = defaultdict(list)
    for r in rows: by_src[r["source"]].append(r)
    rng = random.Random(7)
    srcs = sorted(by_src); rng.shuffle(srcs)
    for s in srcs: rng.shuffle(by_src[s])
    out, i = [], 0
    while any(by_src.values()):                       # round-robin: one figure from each file in turn
        s = srcs[i % len(srcs)]; i += 1
        if by_src[s]:
            r = by_src[s].pop()
            p = preds.get(r["id"])
            out.append({"id": r["id"], "source": r["source"], "page": r["page"], "split": split_of(r["source"]),
                        "suggest": p["label"] if p else "", "p": float(p["p"]) if p else 0})
    return out


ITEMS = order()
LABELS: dict[str, str] = {r["id"]: r["label"] for r in read_csv(SLIDES / "labels.csv")}


def save() -> None:
    write_csv(SLIDES / "labels.csv", [{"id": k, "label": v} for k, v in LABELS.items()], ["id", "label"])


PAGE = """<!doctype html><meta charset=utf-8><title>Label figures</title>
<style>
body{font:15px system-ui;margin:0;display:grid;grid-template-columns:1fr 340px;height:100vh;background:#f4f5f6;color:#1c2530}
#view{display:flex;align-items:center;justify-content:center;padding:16px}
#view img{max-width:100%;max-height:92vh;background:#fff;box-shadow:0 0 0 1px #ccd}
aside{background:#fff;padding:18px;border-left:1px solid #dde;overflow:auto}
.k{display:flex;gap:8px;padding:6px 8px;border-radius:6px;margin:2px 0}.k b{width:18px}
.k.s{background:#dbe7ff}.k small{display:block;color:#667}
#meta{color:#556;font-size:13px;margin:8px 0 14px}#bar{height:6px;background:#e4e7ea;border-radius:3px}
#bar i{display:block;height:100%;background:#2a62c9;border-radius:3px}
</style>
<div id=view><img id=img></div>
<aside><h3 style="margin:0 0 6px">Label figures</h3><div id=meta></div><div id=keys></div>
<p style="color:#556;font-size:13px">Enter accepts the highlighted suggestion. S skips. Backspace undoes.</p>
<div id=stats></div><div id=bar><i></i></div></aside>
<script>
const C=%CLASSES%, H=%HELP%; let items=[], labels={}, i=0, hist=[];
async function load(){const r=await (await fetch('/items')).json(); items=r.items; labels=r.labels; next()}
function next(){while(i<items.length && labels[items[i].id]) i++; show()}
function show(){
  if(i>=items.length){document.getElementById('view').innerHTML='<h2>All done</h2>';return}
  const it=items[i]; document.getElementById('img').src='/img/'+it.id;
  document.getElementById('meta').textContent=`${it.source}, page ${it.page} (${it.split})`;
  document.getElementById('keys').innerHTML=C.map((c,k)=>`<div class="k ${it.suggest==c?'s':''}"><b>${k+1}</b><div>${c}${it.suggest==c?' ('+Math.round(it.p*100)+'%)':''}<small>${H[c]}</small></div></div>`).join('');
  const done=Object.values(labels).filter(v=>v!='skip').length, test=items.filter(x=>x.split=='test'&&labels[x.id]&&labels[x.id]!='skip').length;
  document.getElementById('stats').innerHTML=`<p><b>${done}</b> labelled (${test} test, ${done-test} train) of ${items.length}</p>`;
  document.querySelector('#bar i').style.width=(100*Object.keys(labels).length/items.length)+'%';
}
async function put(lab){const it=items[i]; labels[it.id]=lab; hist.push(i);
  await fetch('/label',{method:'POST',body:JSON.stringify({id:it.id,label:lab})}); i++; next()}
document.onkeydown=async e=>{ if(i>=items.length&&e.key!='Backspace')return;
  const n=parseInt(e.key); if(n>=1&&n<=C.length) return put(C[n-1]);
  if(e.key=='Enter'&&items[i].suggest) return put(items[i].suggest);
  if(e.key=='s'||e.key=='S') return put('skip');
  if(e.key=='Backspace'&&hist.length){i=hist.pop(); const id=items[i].id; delete labels[id];
    await fetch('/label',{method:'POST',body:JSON.stringify({id,label:''})}); show()}};
load();
</script>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, code, body: bytes, ctype: str):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            html = PAGE.replace("%CLASSES%", json.dumps(CLASSES)).replace("%HELP%", json.dumps(HELP))
            return self.send(200, html.encode(), "text/html; charset=utf-8")
        if self.path == "/items":
            return self.send(200, json.dumps({"items": ITEMS, "labels": LABELS}).encode(), "application/json")
        if self.path.startswith("/img/"):
            fid = self.path[5:]
            p = SLIDES / "images" / f"{fid}.png"
            if fid.isalnum() and p.is_file(): return self.send(200, p.read_bytes(), "image/png")
        self.send(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path != "/label": return self.send(404, b"", "text/plain")
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if d["label"] in CLASSES or d["label"] == "skip": LABELS[d["id"]] = d["label"]
        else: LABELS.pop(d["id"], None)
        save()
        self.send(200, b"{}", "application/json")


if __name__ == "__main__":
    if not ITEMS: raise SystemExit("No figures yet: run python ml/collect.py --src <folder> first")
    print(f"{len(ITEMS)} figures, {len(LABELS)} already labelled. Open http://localhost:{PORT}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()

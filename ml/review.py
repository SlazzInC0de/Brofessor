"""Review existing labels: every labelled figure in a grid, grouped by class, with a dropdown to fix it.

    python ml/review.py        then open http://localhost:8766

Changes are written to ml/data/slides/labels.csv at once, and every change is logged to
ml/data/slides/review_log.csv (id, old, new), so the number of corrections can be reported.
"""
from __future__ import annotations

import csv
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import CLASSES, SLIDES, read_csv, write_csv, split_of

PORT = 8766
LOG = SLIDES / "review_log.csv"

MANIFEST = {r["id"]: r for r in read_csv(SLIDES / "manifest.csv")}
LABELS: dict[str, str] = {r["id"]: r["label"] for r in read_csv(SLIDES / "labels.csv")}
ORIGINAL = dict(LABELS)
_first_old: dict[str, str] = {}
for r in read_csv(LOG):  # on restart, the first logged "old" value is the label before review
    _first_old.setdefault(r["id"], r["old"])
ORIGINAL.update(_first_old)

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Review labels</title>
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#f4f5f7;color:#1d2330}
header{position:sticky;top:0;background:#fff;border-bottom:1px solid #dde1e7;padding:10px 18px;display:flex;gap:14px;align-items:center;flex-wrap:wrap;z-index:2}
header h1{font-size:17px;margin:0 8px 0 0}
button.f{border:1px solid #c9cfd8;background:#fff;border-radius:16px;padding:5px 12px;cursor:pointer;font-size:13px}
button.f.on{background:#1d2330;color:#fff;border-color:#1d2330}
#stat{margin-left:auto;font-size:13px;color:#4a5363}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px;padding:14px 18px}
.c{background:#fff;border:2px solid #e3e6eb;border-radius:8px;padding:6px;display:flex;flex-direction:column;gap:6px}
.c.ch{border-color:#e08a00;background:#fff8ec}
.c img{width:100%;height:170px;object-fit:contain;background:#fafafa;cursor:zoom-in}
.c select{font-size:13px;padding:3px}
.c small{color:#6b7383;font-size:11px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
#zoom{position:fixed;inset:0;background:rgba(0,0,0,.8);display:none;align-items:center;justify-content:center;z-index:5}
#zoom img{max-width:92vw;max-height:92vh;background:#fff}
</style></head><body>
<header><h1>Review labels</h1><span id="filters"></span><span id="stat"></span></header>
<main id="grid"></main><div id="zoom" onclick="this.style.display='none'"><img></div>
<script>
const CLASSES = __CLASSES__;
let items = [], show = CLASSES[0];
async function load(){ items = await (await fetch('/data')).json(); draw(); }
function counts(){ const c={}; CLASSES.forEach(k=>c[k]=0); items.forEach(i=>c[i.label]=(c[i.label]||0)+1); return c; }
function draw(){
  const c = counts();
  document.getElementById('filters').innerHTML = CLASSES.map(k=>
    `<button class="f ${k===show?'on':''}" onclick="show='${k}';draw()">${k} (${c[k]||0})</button>`).join(' ');
  const changed = items.filter(i=>i.label!==i.original).length;
  document.getElementById('stat').textContent = `${items.length} labels, ${changed} corrected by you`;
  document.getElementById('grid').innerHTML = items.filter(i=>i.label===show || (i.original===show && i.label!==show)).map(i=>`
    <div class="c ${i.label!==i.original?'ch':''}">
      <img src="/img/${i.id}" loading="lazy" onclick="zoom('${i.id}')">
      <select onchange="setLabel('${i.id}',this.value)">${CLASSES.concat(['skip']).map(k=>
        `<option ${k===i.label?'selected':''}>${k}</option>`).join('')}</select>
      <small title="${i.source}">${i.split} · ${i.source}</small></div>`).join('');
}
function zoom(id){ const z=document.getElementById('zoom'); z.querySelector('img').src='/img/'+id; z.style.display='flex'; }
async function setLabel(id, label){
  await fetch('/set',{method:'POST',body:JSON.stringify({id,label})});
  items.find(i=>i.id===id).label = label; draw();
}
load();
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            return self.send(200, PAGE.replace("__CLASSES__", json.dumps(CLASSES)).encode(), "text/html; charset=utf-8")
        if self.path == "/data":
            out = [{"id": k, "label": v, "original": ORIGINAL.get(k, v), "source": MANIFEST[k]["source"],
                    "split": split_of(MANIFEST[k]["source"])} for k, v in LABELS.items() if k in MANIFEST]
            return self.send(200, json.dumps(out).encode(), "application/json")
        if self.path.startswith("/img/"):
            p = SLIDES / "images" / f"{Path(self.path[5:]).name}.png"
            if p.exists():
                return self.send(200, p.read_bytes(), "image/png")
        self.send(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path != "/set":
            return self.send(404, b"", "text/plain")
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if d.get("id") in LABELS and (d.get("label") in CLASSES or d.get("label") == "skip"):
            old = LABELS[d["id"]]
            if old != d["label"]:
                LABELS[d["id"]] = d["label"]
                write_csv(SLIDES / "labels.csv", [{"id": k, "label": v} for k, v in LABELS.items()], ["id", "label"])
                new_file = not LOG.exists()
                with open(LOG, "a", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    if new_file:
                        w.writerow(["id", "old", "new"])
                    w.writerow([d["id"], old, d["label"]])
        self.send(200, b"{}", "application/json")


if __name__ == "__main__":
    print(f"{len(LABELS)} labels to review. Open http://localhost:{PORT}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()

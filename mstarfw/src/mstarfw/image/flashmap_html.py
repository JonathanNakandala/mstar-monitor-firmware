"""Interactive flash map: one self-contained HTML page (inline CSS and JS, no network, no external assets).

Per 4 KiB sector: partition (largest overlap), heat (percent of non-0xFF bytes), protected state (layout policy, trust
map), second-slot pointer, and, with two or more images, whether the sector differs from the first image. Static tables repeat
everything so the page is complete without scripts. The page carries offsets, lengths and counts only: no image bytes.
"""

from __future__ import annotations

import html
import json

from mstarfw.image import flashmap as fm
from mstarfw.image.compare import Loaded

SECTOR = fm.SECTOR
CSS = ("body{font:14px system-ui,sans-serif;margin:1rem 2rem;color:#222}h1{font-size:1.3rem}h2{font-size:1.05rem;margin-top:1.6rem}"
       "table{border-collapse:collapse;margin:.4rem 0}td,th{border:1px solid #bbb;padding:.15rem .5rem;text-align:left}th{background:#eee}"
       ".grid{display:flex;flex-wrap:wrap;gap:1px;max-width:1100px}.s{width:12px;height:12px;cursor:pointer;box-sizing:border-box}"
       ".s.r{outline:2px solid #b00020;outline-offset:-2px}.s.t{box-shadow:inset 0 0 0 2px #000}.s.k{border:3px solid #e6a100}"
       ".s.c{background-image:linear-gradient(45deg,#fff 25%,transparent 25% 75%,#fff 75%)!important;background-size:6px 6px}"
       "#info{position:sticky;bottom:0;background:#ffd;border:1px solid #cc9;padding:.3rem .6rem;min-height:1.4rem}code{background:#f3f3f3}")
KIND = fm.KINDS
COLOR = {"boot": "#8d8d8d", "descriptor": "#b9a46c", "application": "#3b7dd8", "resource": "#3aa55d", "partition": "#7fbf8e", "opaque": "#5a3d7a",
         "trailer": "#d9822b", "free": "#eeeeee", "gap": "#f4c7c3"}
JS = r"""
const D=JSON.parse(document.getElementById('d').textContent);const info=document.getElementById('info');
const hx=n=>'0x'+n.toString(16).padStart(6,'0');
function paint(){const m=document.getElementById('mode').value;
 D.images.forEach((im,k)=>{const g=document.getElementById('g'+k);g.textContent='';
  im.rows.forEach((r,i)=>{const e=im.extents[r[0]],d=document.createElement('div');let c='s';
   if(r[2]&1)c+=' r';if(r[2]&2)c+=' t';if(r[2]&4)c+=' k';if(r[2]&8)c+=' c';d.className=c;
   d.style.background=m==='heat'?'hsl(215,70%,'+(96-r[1]*0.7)+'%)':D.color[e.kind];
   d.title=hx(i*4096)+' '+e.name+' ('+e.kind+'), '+r[1]+'% used';
   d.onclick=()=>{info.textContent=im.label+' sector '+i+' at '+hx(i*4096)+': '+e.name+', '+r[1]+'% non-0xFF'+(r[2]&1?', refuse range':'')+(r[2]&2?', trust-map range':'')+(r[2]&4?', second-slot pointer':'')+(r[2]&8?', differs from first image':'')};
   g.appendChild(d)})})}
document.getElementById('mode').onchange=paint;paint();
"""


def _t(head: list[str], rows: list[list]) -> str:
    th = "".join(f"<th>{html.escape(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{th}</tr>{body}</table>"


def _hexr(lo: int, hi: int) -> str:
    return f"{lo:#08x}..{hi:#08x}"


def view(items: list[Loaded], result: dict) -> dict:
    """The page model (also the golden/JSON form): per image extents, sector rows, protected ranges, slot, changes, read order."""
    imgs = []
    for it, im in zip(items, result["images"]):
        data = it.image.data
        prot, slot = fm.protected_ranges(data, len(data)), fm.second_slot(data)
        rows = fm.sectors(data, im["extents"], prot, slot)
        imgs.append({"label": im["label"], "size": im["size"], "extents": [{k: e[k] for k in ("name", "kind", "offset", "length", "part", "note")} for e in im["extents"]],
                     "protected": prot, "second_slot": slot, "rows": rows, "changed": [], "touches": []})
    base = items[0].image.data
    for it, v in zip(items[1:], imgs[1:]):
        v["changed"] = fm.changed(base, it.image.data)
        for i in v["changed"]:
            if i < len(v["rows"]):
                v["rows"][i][2] |= fm.F_CHANGED
        v["touches"] = _touches(imgs[0], v)
    for v in imgs:
        v["read_order"] = fm.read_order(v["rows"])
    return {"images": imgs}


def _touches(base: dict, v: dict) -> list[dict]:
    out = []
    for i in v["changed"]:
        names = {v["extents"][v["rows"][i][0]]["name"]} if i < len(v["rows"]) else set()
        if i < len(base["rows"]):
            names.add(base["extents"][base["rows"][i][0]]["name"])
        fl = (v["rows"][i][2] if i < len(v["rows"]) else 0) | (base["rows"][i][2] if i < len(base["rows"]) else 0)
        out.append({"sector": i, "offset": i * SECTOR, "touches": sorted(names), "route": "programmer only" if fl & fm.F_REFUSE else "usb",
                    "trust": bool(fl & fm.F_TRUST)})
    return out


def _legend() -> str:
    sw = "".join(f'<span style="background:{c};padding:0 .6rem;margin:0 .2rem"></span>{k} ' for k, c in COLOR.items())
    return (f"<p>{sw}| red outline: layout-policy refuse range; black inset: trust-map range (opaque partition, signature tail, unchecked prefix); "
            "amber border: second-slot pointer; hatched: sector differs from the first image. One cell is one 4 KiB sector.</p>")


def render(v: dict) -> str:
    payload = {"color": COLOR, "images": [{"label": i["label"], "extents": i["extents"], "rows": i["rows"]} for i in v["images"]]}
    data = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    body = ["<h1>Interactive flash map</h1>", "<p>Offline and static. Offsets, lengths and counts only; no image bytes, keys or signatures are embedded. "
            "Read-back order is this tool's own computation [I]; protected ranges come from the shared layout policy and the trust map.</p>",
            '<p>Colour by <select id="mode"><option value="kind">partition kind</option><option value="heat">heat (non-0xFF share)</option></select></p>', _legend()]
    for k, im in enumerate(v["images"]):
        body += [f"<h2>{html.escape(im['label'])} ({im['size']:,} B, {len(im['rows'])} sectors)</h2>", f'<div class="grid" id="g{k}"></div>']
        body += ["<h3>Partitions and regions</h3>", _t(["region", "kind", "offset", "end", "bytes", "note"],
                 [[e["name"], e["kind"], f"{e['offset']:#08x}", f"{e['offset'] + e['length']:#08x}", f"{e['length']:,}", e["note"]] for e in im["extents"]])]
        body += ["<h3>Protected ranges</h3>", _t(["source", "range", "label"], [[r["source"], _hexr(r["start"], r["end"]), r["label"]] for r in im["protected"]])]
        s = im["second_slot"]
        body.append("<h3>Second slot</h3><p>" + ("no descriptor found" if s is None else f"descriptor second-slot word: {'armed, pointer ' + format(s['start'], '#08x') if s['armed'] else 'not armed (zero)'}; slot extent [U]") + "</p>")
        if k:
            body += [f"<h3>Sectors that differ from {html.escape(v['images'][0]['label'])}: {len(im['changed'])}</h3>",
                     _t(["sector", "offset", "touches", "route", "trust-map range"], [[c["sector"], f"{c['offset']:#08x}", ", ".join(c["touches"]), c["route"], "yes" if c["trust"] else ""] for c in im["touches"]])]
        body += ["<h3>Programmer read-back order</h3>", _t(["order", "start", "end", "sectors", "class"],
                 [[r["order"], f"{r['start']:#08x}", f"{r['end']:#08x}", r["sectors"], r["class"]] for r in im["read_order"]])]
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>Interactive flash map</title><style>{CSS}</style></head><body>\n'
            + "\n".join(body) + f'\n<div id="info">click a sector</div>\n<script id="d" type="application/json">{data}</script>\n<script>{JS}</script>\n</body></html>\n')

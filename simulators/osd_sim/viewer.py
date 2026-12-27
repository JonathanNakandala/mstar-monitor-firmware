"""One HTML file with a picture per button press. Arrow keys step through them; nothing is loaded from the network."""

from __future__ import annotations

import base64
import html
import json

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Menu simulator</title>
<style>body{font:14px system-ui;background:#161616;color:#ddd;margin:0;display:flex;height:100vh}
nav{width:26em;overflow:auto;padding:1em;border-right:1px solid #333}ol{padding:0;list-style:none}
li{cursor:pointer;margin:.3em 0}li.on{color:#5b9bd5;font-weight:600}main{flex:1;padding:1em;overflow:auto}
img{max-width:100%;border:1px solid #444}</style>
<nav><p>Arrow keys step through the presses.</p><ol>LIST</ol></nav><main><img alt="The simulated menu"></main>
<script>const pictures=DATA,items=[...document.querySelectorAll("li")],image=document.querySelector("img");let now=0;
function go(n){now=Math.max(0,Math.min(pictures.length-1,n));image.src="data:image/png;base64,"+pictures[now];
items.forEach((e,i)=>e.classList.toggle("on",i===now))}
items.forEach((e,i)=>e.onclick=()=>go(i));
onkeydown=e=>{if(["ArrowRight","ArrowDown"].includes(e.key))go(now+1);if(["ArrowLeft","ArrowUp"].includes(e.key))go(now-1)};
go(0)</script></html>
"""


def page(steps: list[tuple[str, bytes]]) -> str:
    """`steps`: (what happened, PNG file) for each press."""
    items = "".join(f"<li>{i}. {html.escape(text)}</li>" for i, (text, _) in enumerate(steps))
    data = json.dumps([base64.b64encode(png).decode() for _, png in steps])
    return PAGE.replace("LIST", items, 1).replace("DATA", data, 1)

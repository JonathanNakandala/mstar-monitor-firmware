"""`mstarfw map --svg`: what kind of data fills each firmware file, as an SVG. Standard library only.

The regions are those of `flashmap.extents`, the places left out are those of `leftout.of_parsed`: this module adds no
reading rule and opens nothing. A region the other commands cannot name is "unknown"; a closed one is "protected", with
its position and size only. A stretch that belongs to no region counts as "empty" where every byte is 0x00 or 0xFF.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

from mstarfw.image import compare as cmp
from mstarfw.image import flashmap, leftout, trustmap

# kind -> (words, fill). "protected" and "unknown" are patterns, so that they do not rest on colour alone.
KINDS = {"start": ("start code", "#f2a600"), "program": ("program", "#257de0"), "menu": ("menu data", "#f47230"),
         "input": ("input chip firmware", "#00b894"), "signature": ("signature", "#6a4ce2"), "protected": ("protected", "url(#protected)"),
         "unknown": ("unknown", "url(#unknown)"), "empty": ("empty (all 00 or FF)", "#ffffff"), "check": ("checksum, end marker", "#191919")}
MENU_WORDS = {"mst-bitmaps": "pictures", "mst-strings": "texts", "tnof-font": "fonts"}
BLOCK = 4096
TAIL_LIMIT = 4096  # a longer run of bytes behind the trailer is not taken for a signature
W, PAD, BAR_W, BAR_H = 900, 20, 860, 30
INK, SOFT = "#191919", "#4d4d4d"


def _blank(chunk: bytes) -> bool:
    return chunk.count(0) == len(chunk) or chunk.count(0xFF) == len(chunk)


def _filler(data: bytes, start: int, end: int) -> list[dict]:
    """A stretch that belongs to no region, cut into empty and unknown parts."""
    out: list[dict] = []
    at = start
    while at < end:
        stop = min(end, at - at % BLOCK + BLOCK)
        kind = "empty" if _blank(data[at:stop]) else "unknown"
        if out and out[-1]["kind"] == kind:
            out[-1]["length"] += stop - at
        else:
            out.append({"offset": at, "length": stop - at, "kind": kind, "name": "no region", "what": ""})
        at = stop
    return out


def _signature(data: bytes) -> tuple[int, int] | None:
    try:
        tail = trustmap.build(data).tail
    except Exception:  # noqa: BLE001 - another layout: no signature is claimed
        return None
    if tail.get("shape") == "hp-rsa2048":
        return tail["signature"]["offset"], tail["key_block"]["offset"] + tail["key_block"]["length"]
    if tail.get("shape") == "binary" and tail["length"] <= TAIL_LIMIT:
        return tail["offset"], tail["offset"] + tail["length"]
    return None


def _kind(e: dict) -> tuple[str, str]:
    """(kind, what the reading commands say it is) of one region of `flashmap.extents`."""
    if e["kind"] in ("boot", "descriptor"):
        return "start", e["note"]
    if e["kind"] == "application":
        return "program", "compressed main program"
    if e["kind"] == "trailer":
        return "check", e["note"]
    if e["part"] == "d000":
        return "check", "end marker"
    if e["part"] == "010f" and e["kind"] != "opaque":
        return "input", e["note"].removeprefix("raw ").strip("()")
    if e["kind"] == "resource":
        word = e["note"].split(";")[0]
        return "menu", MENU_WORDS.get(word, word)
    return "unknown", e["note"]


def parts(image) -> list[dict]:
    """Contiguous parts of one parsed image from 0 to its end: offset, length, kind, name, what."""
    data = image.data
    sig = _signature(data)
    out: list[dict] = []
    for e in flashmap.extents(image):
        start, end = e["offset"], e["offset"] + e["length"]
        if e["kind"] in ("gap", "free"):
            if sig and start <= sig[0] < sig[1] <= end:
                out += _filler(data, start, sig[0])
                out.append({"offset": sig[0], "length": sig[1] - sig[0], "kind": "signature", "name": "after trailer",
                            "what": "signature, with any text fields in front of it"})
                out += _filler(data, sig[1], end)
            else:
                out += _filler(data, start, end)
            continue
        kind, what = _kind(e)
        out.append({"offset": start, "length": e["length"], "kind": kind, "name": e["name"], "what": what,
                    **({"unpacked": e["inflated"]} if e["inflated"] else {})})
    for area in leftout.of_parsed(image):
        out = _cover(out, area.start, area.end, area.what)
    return out


def _cover(rows: list[dict], lo: int, hi: int, words: str) -> list[dict]:
    """Mark `[lo, hi)` as protected, cutting the rows it reaches into."""
    out = []
    for r in rows:
        start, end = r["offset"], r["offset"] + r["length"]
        a, b = max(start, lo), min(end, hi)
        if a >= b:
            out.append(r)
            continue
        if start < a:
            out.append({**r, "length": a - start})
        name = words.split(",")[0] if words.startswith("partition ") else r["name"]
        out.append({"offset": a, "length": b - a, "kind": "protected", "name": name, "what": words.removeprefix(f"{name}, ")})
        if b < end:
            out.append({**r, "offset": b, "length": end - b})
    return out


def collect(items: list[cmp.Loaded]) -> dict:
    """The data behind the picture: offsets, sizes, kinds and words. No bytes and no hashes."""
    return {"files": [{"label": it.label, "size": it.size, "parts": parts(it.image)} for it in items if it.image is not None]}


def _text(x: float, y: float, words: str, size: int = 14, fill: str = INK, anchor: str = "start", bold: bool = False) -> str:
    weight = ' font-weight="600"' if bold else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"{weight}>{escape(words)}</text>'


def _size(n: int) -> str:
    if n >= 1 << 20:
        return f"{n / (1 << 20):.2f} MiB"
    return f"{n / 1024:.0f} KiB" if n >= 10 * 1024 else f"{n:,} B"


def _shares(f: dict) -> str:
    totals: dict[str, int] = {}
    for p in f["parts"]:
        totals[p["kind"]] = totals.get(p["kind"], 0) + p["length"]
    out = []
    for k, (words, _) in KINDS.items():
        if k == "check" or not (n := totals.get(k)):
            continue
        share = 100 * n / f["size"]
        out.append(f"{words.split(' (')[0]} {share:.0f} %" if share >= 0.95 else f"{words.split(' (')[0]} {_size(n)}")
    return " · ".join(out)


def _runs(f: dict) -> list[dict]:
    """Neighbours of one kind and word, joined: 20 font partitions are drawn as one block."""
    out: list[dict] = []
    for p in f["parts"]:
        word = p["what"] if p["kind"] == "menu" else KINDS[p["kind"]][0].split(" (")[0]
        if out and out[-1]["kind"] == p["kind"] and out[-1]["word"] == word:
            out[-1]["length"] += p["length"]
        else:
            out.append({"offset": p["offset"], "length": p["length"], "kind": p["kind"], "word": word})
    return out


def _bar(f: dict, y: float) -> list[str]:
    px = BAR_W / f["size"]
    out = [_text(PAD, y - 8, f["label"], 15, bold=True), _text(PAD + BAR_W, y - 8, f"{f['size']:,} B", 14, SOFT, "end")]
    runs = _runs(f)
    # small signature and protected parts are widened to stay visible, and drawn last so that nothing covers them
    for r in sorted(runs, key=lambda r: r["kind"] in ("signature", "protected")):
        x, w = PAD + r["offset"] * px, r["length"] * px
        if r["kind"] in ("signature", "protected") and w < 2.5:
            x, w = min(x, PAD + BAR_W - 2.5), 2.5
        tip = f"{r['word']}: {r['offset']:#x}, {r['length']:,} B"
        out.append(f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{BAR_H}" fill="{KINDS[r["kind"]][1]}" stroke="#ffffff" '
                   f'stroke-width="{1 if w > 3 else 0}"><title>{escape(tip)}</title></rect>')
    for r in runs:
        x, w = PAD + r["offset"] * px, r["length"] * px
        if r["kind"] != "check" and w >= 8 * len(r["word"]) + 8:
            chip = 7.6 * len(r["word"]) + 8
            out.append(f'<rect x="{x + w / 2 - chip / 2:.1f}" y="{y + 6}" width="{chip:.1f}" height="18" rx="3" fill="#ffffff"/>')
            out.append(_text(x + w / 2, y + 19.5, r["word"], 13, anchor="middle"))
    out.append(f'<rect x="{PAD}" y="{y}" width="{BAR_W}" height="{BAR_H}" fill="none" stroke="#767676"/>')
    out.append(_text(PAD, y + BAR_H + 18, _shares(f), 13, SOFT))
    return out


def _wrap(words: str, width: int) -> list[str]:
    lines = [""]
    for word in words.split():
        if lines[-1] and len(lines[-1]) + 1 + len(word) > width:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return lines


def _listing(f: dict, y: float) -> tuple[list[str], float]:
    out = [_text(PAD, y, f"{f['label']}: every region", 14, bold=True)]
    cols = (PAD, 110, 205, 315, 500)
    y += 22
    out += [_text(x, y, h, 12, SOFT) for x, h in zip(cols, ("offset", "bytes", "region", "kind", "what the file or the tool says"))]
    for p in f["parts"]:
        y += 18
        what = p["what"] + (f"; unpacked {p['unpacked']:,} B" if p.get("unpacked") else "")
        lines = _wrap(what, 62)
        row = (f"{p['offset']:#09x}", f"{p['length']:,}", p["name"], KINDS[p["kind"]][0].split(" (")[0], lines[0])
        out += [_text(x, y, v, 12) for x, v in zip(cols, row)]
        for more in lines[1:]:
            y += 15
            out.append(_text(cols[4], y, more, 12))
    return out, y + 36


def render(data: dict, *, table: bool = True, title: str = "What is in the firmware file") -> str:
    """One bar per file, each as wide as its whole file; with `table`, every region listed below."""
    files = data["files"]
    legend: list[str] = []
    x, ly = float(PAD), 62
    for words, fill in KINDS.values():
        step = 30 + 7.2 * len(words)
        if x + step > W - PAD:
            x, ly = float(PAD), ly + 20
        legend.append(f'<rect x="{x:.1f}" y="{ly}" width="14" height="14" fill="{fill}" stroke="#767676" stroke-width="0.75"/>')
        legend.append(_text(x + 19, ly + 12, words, 13))
        x += step + 6
    body: list[str] = []
    y = ly + 18.0
    for f in files:
        y += 24
        body += _bar(f, y)
        y += BAR_H + 34
    if table:
        for f in files:
            lines, y = _listing(f, y + 10)
            body += lines
    height = int(y + 16)
    described = "; ".join(f"{f['label']}: {_shares(f)}" for f in files)
    head = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" role="img" '
            f'font-family="system-ui, -apple-system, Segoe UI, sans-serif">',
            f"<title>{escape(title)}</title><desc>{escape(described)}</desc>",
            '<defs><pattern id="protected" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            '<rect width="6" height="6" fill="#5c5c5c"/><rect width="2" height="6" fill="#d0d0d0"/></pattern>'
            '<pattern id="unknown" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="#d9d9d9"/>'
            '<circle cx="3" cy="3" r="1.3" fill="#6b6b6b"/></pattern></defs>',
            f'<rect width="{W}" height="{height}" fill="#ffffff"/>',
            _text(PAD, 28, title, 18, bold=True), _text(PAD, 48, "Each bar is one whole file, from its first byte to its last.", 13, SOFT)]
    return "\n".join([*head, *legend, *body, "</svg>"]) + "\n"

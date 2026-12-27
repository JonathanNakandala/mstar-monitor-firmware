"""Cross-firmware comparison: partitions, resource containers, shared application runs, image identity.

Offline and read only. Inputs are firmware files or ZIPs (the largest .bin member is used, or --member). Only MStar
images (the 54 45 4c 09 58 33 69 00 partition table) are opened; any other file is reported by size and sha256 and
is never parsed. Closed partitions (Secure R2 0109, 0817/0827 where they are not released, end marker d000) are reported by
presence and length only: their bytes are not compared, hashed or printed.

Layout: `compare_inputs` (loading), this module (partition table), `compare_resources`, `compare_runs`; this module re-exports all of them.
"""

from __future__ import annotations

from mstarfw.codecs import resources
from mstarfw.core.io import sha256

from .compare_inputs import APP, Loaded, _content, _parts_of, load_inputs  # noqa: F401
from .compare_resources import compare_resources, diff_bitmaps, diff_resource, diff_strings, render_resources  # noqa: F401
from .compare_runs import identity_summary, render_runs, render_summary, shared_run_map, shared_runs  # noqa: F401


# ---- per partition table ------------------------------------------------------------------------------------


def compare_partitions(items: list[Loaded]) -> dict:
    """One row per partition id over all inputs: present, size, content hash, and which inputs are identical."""
    maps = {it.label: (_parts_of(it.image) if it.image else None) for it in items}
    opaque = {it.label: {f"{i:04x}": p for i, p in it.image.partitions.items() if p.opaque_reason} for it in items if it.image}
    ids = []
    for m in maps.values():
        for k in m or {}:
            if k not in ids:
                ids.append(k)
    ids = [APP] + sorted(i for i in ids if i != APP)
    rows = []
    for pid in ids:
        entries, groups = [], {}
        any_opaque = False
        for it in items:
            m = maps[it.label]
            if m is None:
                entries.append({"label": it.label, "present": None, "note": "not an MStar image"})
                continue
            if pid not in m:
                entries.append({"label": it.label, "present": False})
                continue
            c = m[pid]
            if c is None:
                any_opaque = True
                p = opaque[it.label][pid]
                entries.append({"label": it.label, "present": True, "stored_length": p.entry.length, "opaque": p.opaque_reason})
                continue
            h = sha256(c)
            groups.setdefault(h, []).append(it.label)
            e = {"label": it.label, "present": True, "size": len(c), "sha256": h}
            if pid != APP:
                p = it.image.partitions[int(pid, 16)]
                e["stored_length"] = p.entry.length
                e["compressed"] = p.compressed
                e["resource"] = resources.detect(c)
            entries.append(e)
        present = [e for e in entries if e.get("present")]
        if any_opaque:
            relation = "opaque (not compared)"
        elif len(present) < len([e for e in entries if e.get("present") is not None]):
            relation = "absent in some"
        elif len(groups) == 1:
            relation = "identical" if len(present) > 1 else "single"
        else:
            relation = "different"
        rows.append({"id": pid, "relation": relation, "entries": entries, "identical_groups": [v for v in groups.values()]})
    return {"inputs": [{"label": it.label, "path": it.path, "size": it.size, "sha256": it.file_sha256, "note": it.note} for it in items],
            "partitions": rows}


def render_partitions(r: dict) -> str:
    labels = [i["label"] for i in r["inputs"]]
    lines = ["inputs: " + ", ".join(f"{i}={l}" for i, l in enumerate(labels))]
    for i in r["inputs"]:
        if i["note"]:
            lines.append(f"  {i['label']}: {i['note']}")
    lines.append(f"{'part':<12} {'relation':<22} " + " ".join(f"{i:>10}" for i in range(len(labels))))
    for row in r["partitions"]:
        cells = []
        for e in row["entries"]:
            if e.get("present") is None:
                cells.append("n/a")
            elif not e["present"]:
                cells.append("absent")
            elif "size" in e:
                cells.append(str(e["size"]))
            else:
                cells.append(f"{e['stored_length']}*")
        grp = ""
        if row["relation"] == "different" or (row["relation"] == "absent in some" and len(row["identical_groups"]) > 1):
            index = {l: n for n, l in enumerate(labels)}
            grp = "  groups " + " | ".join(",".join(str(index[x]) for x in g) for g in row["identical_groups"])
        lines.append(f"{row['id']:<12} {row['relation']:<22} " + " ".join(f"{c:>10}" for c in cells) + grp)
    lines.append("sizes are inflated content bytes; * = opaque partition, stored length only, never compared")
    return "\n".join(lines)

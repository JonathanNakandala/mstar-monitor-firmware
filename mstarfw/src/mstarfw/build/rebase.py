"""Rebase a recipe onto a new base image: classify every edit or region, run the gates, write a
byte-stable `mstarfw.rebase-report/1`, and a new recipe only when every row is `unchanged-location` or `moved`.

Generic by design: nothing here knows a family or a vendor. A new vendor release is just a new base image; the family
profile, the layout policy and the protected-domain data (`mstarfw.protected`) carry every family difference.

Recipes: a patch file (`image/patchfile.py`, edits located by offset with an optional anchor) or a build manifest
(`mstarfw.build/1`, regions located by id, start and length). Relocation of patch edits is `image/anchor.rebase` (shape and
window-hash anchors); it is called, not copied.

Gates (`gates` in the report): `family` (library `family_id`, SoC string, signature family), `image-kind` (a manifest needs a
`full-dump`), `layout` (the new base parses; a manifest still tiles) and `protected` (`mstarfw.protected`: HDCP
has no override, a dangerous range needs a valid catalogue approval). A failed gate stops the rebase before any recipe is written.

Key safety: the report holds offsets, lengths, classes, whole-image hashes and 16-hex window hashes of non-protected edit
context only. A window is never hashed when its edit touches a protected range, and no sealed region is read at all (a
manifest's sealed regions are located by the new base's table; their hashes are carried from the recipe and the report says so).
"""

from __future__ import annotations

import copy
import hashlib
import json
import zlib
from dataclasses import dataclass, replace

from mstarfw import protected, protected_layout
from mstarfw.build import manifest as man
from mstarfw.build import regions as reg
from mstarfw.core import trailer
from mstarfw.core.errors import FormatError, MstarfwError
from mstarfw.image import anchor as anchor_mod
from mstarfw.image import layout as layout_mod
from mstarfw.image import patchfile, patchrun
from mstarfw.image import preflight as image_preflight
from mstarfw.image.model import FirmwareImage

SCHEMA = "mstarfw.rebase-report/1"
CLASSES = ("unchanged-location", "moved", "changed-context", "missing")
IMAGE_KINDS = ("full-dump", "update-image")
GATES = ("family", "image-kind", "layout", "protected")
REFUSED_EXIT = 3  # a family or image-kind refusal is an input error (refused:family, refused:image-kind)


@dataclass(frozen=True)
class BaseMeta:
    """What the library knows about a base image (library field names). Unknown values are None, never guessed."""

    sha256_image: str | None = None
    version: str | None = None
    library_id: str | None = None
    image_kind: str | None = None
    size: int | None = None
    family_id: str | None = None
    signature_family: str | None = None


@dataclass
class Rebase:
    report: dict
    recipe_text: str | None = None  # the new recipe (TOML or JSON) when the outcome allows one
    exit_code: int = 0  # 0 written, 1 stopped, REFUSED_EXIT refused:family / refused:image-kind


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def render_json(doc: dict) -> str:
    """The bytes written for a report: sorted keys, indent 1, one trailing newline."""
    return json.dumps(doc, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


def seal(doc: dict) -> dict:
    """Set `rebase_id` to the hash of everything else (idempotent)."""
    body = {k: v for k, v in doc.items() if k != "rebase_id"}
    return {**body, "rebase_id": hashlib.sha256(canonical(body)).hexdigest()}


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _hx(n: int | None) -> str | None:
    return None if n is None else f"{n:#x}"


def _gate(gid: str, ok: bool, detail: str) -> dict:
    return {"id": gid, "status": "pass" if ok else "fail", "detail": detail}


def _kind_of(size: int, want: int | None, given: str | None) -> str:
    if given is not None:
        return given
    return "full-dump" if want is None or size == want else "update-image"


# ---------------------------------------------------------------- gates shared by both recipe kinds


def _family_gate(recipe_family_id: str, soc: str | None, new: BaseMeta, old: BaseMeta, new_data: bytes, old_data: bytes | None,
                 recipe_soc: str | None) -> tuple[dict, list[str]]:
    problems, notes = [], []
    if recipe_family_id:
        if not new.family_id:
            problems.append("the new base's family_id was not given")
        elif new.family_id != recipe_family_id:
            problems.append(f"family_id differs: recipe {recipe_family_id}, new base {new.family_id}")
    else:
        notes.append("the recipe carries no family_id: only the SoC string and the signature family were compared")
    if recipe_soc is not None and soc != recipe_soc:
        problems.append(f"SoC string differs: recipe {recipe_soc}, new base {soc}")
    new_sig = image_preflight.signature_shape(new_data)
    if old_data is not None:
        old_sig = image_preflight.signature_shape(old_data)
        a, b = (old_sig.family if old_sig else None), (new_sig.family if new_sig else None)
        if a != b:
            problems.append(f"signature family differs: old base {a}, new base {b}")
    detail = "; ".join(problems) if problems else "family_id and signature family agree" + ("" if not notes else " (" + "; ".join(notes) + ")")
    return _gate("family", not problems, detail), notes


def _base_block(meta: BaseMeta, *, with_family: bool) -> dict:
    d = {"sha256_image": meta.sha256_image, "version": meta.version, "library_id": meta.library_id, "image_kind": meta.image_kind, "size": meta.size}
    if with_family:
        d["family_id"] = meta.family_id
        d["signature_family"] = meta.signature_family
    return d


def _protected_label(v: protected.Verdict) -> str:
    if v.refused or v.unplaced:  # unknown means protected
        return "hdcp"
    hit = v.unapproved + v.approved
    return "dangerous:" + (hit[0].row or hit[0].range_id) if hit else "none"


def _finish(doc: dict, recipe_text: str | None, new_recipe: dict | None) -> Rebase:
    doc["new_recipe"] = new_recipe
    sealed = seal(doc)
    refused = [g for g in doc["gates"] if g["status"] == "fail" and g["id"] in ("family", "image-kind")]
    code = REFUSED_EXIT if refused else (0 if doc["outcome"] in ("manifest-written", "patch-written") else 1)
    return Rebase(sealed, recipe_text, code)


def _outcome(counts: dict, gates: list[dict]) -> str:
    if any(g["status"] == "fail" for g in gates):
        return "refused-gate"
    if counts["missing"]:
        return "stopped-missing"
    if counts["changed-context"]:
        return "stopped-changed-context"
    return ""  # written (kind decided by the caller)


def _skeleton(recipe: dict, old: BaseMeta, new: BaseMeta, gates: list[dict]) -> dict:
    return {"schema": SCHEMA, "recipe": recipe, "old_base": _base_block(old, with_family=False), "new_base": _base_block(new, with_family=True),
            "gates": gates, "patches": [], "counts": {c: 0 for c in CLASSES}, "verifiers": [], "judge": {"ran": False, "verdict": None, "report_sha256_16": None},
            "outcome": "refused-gate", "unknowns": []}


# ---------------------------------------------------------------- patch recipes


def _window_old(content: bytes | None, e: patchfile.Edit) -> tuple[int, int, str | None]:
    """(before, after, recorded or old-base hash) of the context window for an edit, or the default window with no old hash."""
    if anchor_mod.is_window(e.anchor):
        b, a, h = anchor_mod.parse_window(e.anchor)
        return b, a, h
    if content is not None and content[e.offset:e.offset + e.length] == e.old:
        return anchor_mod.WINDOW_BEFORE, anchor_mod.WINDOW_AFTER, anchor_mod.window_hash(content, e.offset, e.length, anchor_mod.WINDOW_BEFORE, anchor_mod.WINDOW_AFTER)
    return anchor_mod.WINDOW_BEFORE, anchor_mod.WINDOW_AFTER, None


def _row_protection(new_data: bytes, pf: patchfile.PatchFile, e: patchfile.Edit, offset: int, catalogue) -> str:
    if e.target != "app":
        return "hdcp" if e.ident in protected.hdcp_partition_ids() else "none"
    return _protected_label(protected.check_change(new_data, None, approvals=pf.approvals, catalogue=catalogue, app_spans=[(offset, offset + e.length)]))


def rebase_patch(pf: patchfile.PatchFile, new_data: bytes, *, recipe_sha256: str, recipe_file: str = "", new_meta: BaseMeta | None = None,
                 old_data: bytes | None = None, old_meta: BaseMeta | None = None, threshold: float = anchor_mod.DEFAULT_THRESHOLD,
                 radius: int | None = anchor_mod.DEFAULT_RADIUS, catalogue: dict[str, dict] | None = None, new_name: str = "") -> Rebase:
    """Rebase a patch file onto `new_data`. `old_data` (the base the recipe was made for) is optional: it supplies the old context
    window of edits that carry no anchor."""
    cat = protected.load_catalogue() if catalogue is None else catalogue
    nm = new_meta or BaseMeta()
    om = old_meta or BaseMeta()
    new_hash = _sha(new_data)
    nm = replace(nm, sha256_image=new_hash, size=len(new_data), image_kind=nm.image_kind or "unknown")
    om = replace(om, sha256_image=om.sha256_image or (_sha(old_data) if old_data is not None else (pf.image_sha256[0] if pf.image_sha256 else None)),
                 size=om.size if om.size is not None else (len(old_data) if old_data is not None else None))
    recipe = {"name": pf.name, "kind": "patch", "sha256": recipe_sha256, "family_id": pf.family_id or None, "bases": sorted(pf.image_sha256)}
    unknowns: list[str] = ["partition-target edits are checked by the partition-id rule only (decoded offsets do not map to flash ranges)",
                           "verifiers and the emulator judge were not run: they need a built image (apply the new patch, then preflight and attest)"]
    try:
        img = FirmwareImage.parse(new_data)
    except MstarfwError as e:
        gates = [_gate("family", True, "not evaluated: the new base does not parse"), _gate("image-kind", True, "patch files accept any parsable image"),
                 _gate("layout", False, f"the new base does not parse: {e}"), _gate("protected", True, "not evaluated")]
        doc = _skeleton(recipe, om, nm, gates)
        doc["unknowns"] = unknowns
        return _finish(doc, None, None)
    nm = replace(nm, signature_family=(lambda s: s.family if s else "none")(image_preflight.signature_shape(new_data)))
    fam, _ = _family_gate(pf.family_id, patchrun.soc_of(img), nm, om, new_data, old_data, pf.family)
    kind_ok = nm.image_kind in IMAGE_KINDS + ("unknown",)
    gates = [fam, _gate("image-kind", kind_ok, "a patch file rebases onto a full dump or an update image" if kind_ok else f"unknown image_kind {nm.image_kind!r}"),
             _gate("layout", True, "the new base parses")]
    doc = _skeleton(recipe, om, nm, gates)
    doc["unknowns"] = unknowns
    if fam["status"] == "fail" or not kind_ok:
        gates.append(_gate("protected", True, "not evaluated: an earlier gate failed"))
        return _finish(doc, None, None)

    old_img = FirmwareImage.parse(old_data) if old_data is not None else None
    if old_img is not None:
        patchfile.refuse_addresses(pf, old_img.desc)
    moved_pf, relocs = anchor_mod.rebase(pf, new_data, threshold=threshold, force=False, radius=radius)
    by_n = {r.n: r for r in relocs}
    rows, new_edits, prot_fail = [], [], []
    for n, (e, ne) in enumerate(zip(pf.edits, moved_pf.edits), 1):
        content = anchor_mod.content_of(img, e.target)
        old_content = anchor_mod.content_of(old_img, e.target) if old_img is not None else None
        before, after, old_win = _window_old(old_content, e)
        r = by_n.get(n)
        kind = "window" if anchor_mod.is_window(e.anchor) else ("shape" if e.anchor else "none")
        if content is None:
            cls, found, score = "missing", None, None
        elif r is None:  # the stored offset already holds `old` (or lies outside: anchor.rebase leaves both alone)
            holds = content[e.offset:e.offset + e.length] == e.old
            if not holds:
                cls, found, score = "missing", None, None
            else:
                found, score = e.offset, None
                new_win = anchor_mod.window_hash(content, found, e.length, before, after)
                cls = "changed-context" if (old_win is not None and new_win != old_win) else "unchanged-location"
        elif r.rebased:
            cls, found, score = "moved", ne.offset, r.score
        else:
            carries = r.found_offset is not None and content[r.found_offset:r.found_offset + e.length] == e.old
            cls, found, score = ("changed-context" if carries else "missing"), (r.found_offset if carries else None), (r.score if carries and kind == "shape" else None)
        # protection of the stored span and of the resolved span; windows are never hashed for a protected row
        prot = _row_protection(new_data, pf, e, e.offset, cat)
        if found is not None and found != e.offset and prot == "none":
            prot = _row_protection(new_data, pf, e, found, cat)
        new_win = None
        if prot == "none" and content is not None and found is not None:
            new_win = anchor_mod.window_hash(content, found, e.length, before, after)
        if prot != "none":
            old_win = None
        if prot == "hdcp" or prot.startswith("dangerous:"):
            prot_fail.append(prot)
        if cls == "moved" and kind == "none":
            kind = "shape"
        rows.append({"id": f"edit-{n}", "target": e.target, "old_offset": _hx(e.offset), "new_offset": _hx(found), "delta": None if found is None else found - e.offset,
                     "class": cls, "anchor": {"kind": kind, "score": None if score is None else round(score, 4),
                                              "window_sha256_16_old": old_win, "window_sha256_16_new": new_win},
                     "old_bytes_at_new_site": "n/a" if found is None else ("equal" if content[found:found + e.length] == e.old else "differs"), "protected": prot})
        new_edits.append((e, found))
    doc["patches"] = rows
    for row in rows:
        doc["counts"][row["class"]] += 1

    # protected-domain gate on the new base: hdcp never passes; a dangerous span passes only with a valid catalogue approval (carried from the recipe)
    spans = [(f, f + e.length) for e, f in new_edits if e.target == "app" and f is not None]
    verdict = protected.check_change(new_data, None, approvals=pf.approvals, catalogue=cat, app_spans=spans) if spans else protected.Verdict()
    ids = protected.hdcp_partition_ids()
    id_hit = [e.target for e in pf.edits if e.ident in ids]
    ok = verdict.ok and not id_hit
    detail = "no edit touches a protected range of the new base" if ok else (verdict.message() if not verdict.ok else f"partition-id rule: {id_hit}")
    if ok and verdict.approved:
        detail = "dangerous range(s) covered by a valid approval: " + ", ".join(sorted({f.row or f.range_id for f in verdict.approved}))
    gates.append(_gate("protected", ok, detail))
    if verdict.notes:
        doc["unknowns"] += list(verdict.notes)

    stop = _outcome(doc["counts"], gates)
    if stop:
        doc["outcome"] = stop
        return _finish(doc, None, None)
    # every row is unchanged-location or moved and every gate passed: write the new patch (offsets, anchors and base lists refreshed)
    edits = []
    for e, found in new_edits:
        ne = replace(e, offset=found)
        content = anchor_mod.content_of(img, e.target)
        anc = ne.anchor
        try:
            if not anc or anchor_mod.is_window(anc):
                before, after, _ = _window_old(None, e)
                anc = anchor_mod.make_window_anchor(content, ne, before=before, after=after)
            else:
                anc = anchor_mod.make_anchor(content, ne)
        except (ValueError, FormatError, IndexError):
            anc = ne.anchor
        edits.append(replace(ne, anchor=anc))
    crcs = tuple(sorted((t, zlib.crc32(anchor_mod.content_of(img, t))) for t, _ in pf.target_crc32 if anchor_mod.content_of(img, t) is not None))
    shas = tuple(dict.fromkeys(list(pf.image_sha256) + [new_hash]))
    new_pf = replace(pf, name=new_name or pf.name, edits=tuple(edits), image_sha256=shas, target_crc32=crcs, path="",
                     fw_version=patchrun.fw_version_of(img) if pf.fw_version is not None else None, family_id=pf.family_id or (nm.family_id or ""))
    text = patchfile.to_toml(new_pf)
    doc["outcome"] = "patch-written"
    return _finish(doc, text, {"file": recipe_file, "sha256": _sha(text.encode())})


# ---------------------------------------------------------------- manifest recipes


def _layout_regions(data: bytes) -> dict[str, tuple[int, int | None]]:
    """id -> (start, length) from the image's table only; no region content is read or hashed. `trailer-text` has a start only."""
    p = reg.plan_of(data)
    out: dict[str, tuple[int, int | None]] = {"boot": (0, p.prefix), "prefix-app": (p.prefix, p.entries[0].address - p.prefix)}
    for e in p.entries:
        out[f"partition-{e.ident:04x}"] = (e.address, e.length)
    whole = trailer.whole_file(data, p.trailer_at, layout_mod.scan(data).quirks)
    if whole is not None:
        out["after-trailer"], out[trailer.WHOLE_FILE] = (p.trailer_at + 4, whole - p.trailer_at - 4), (whole, 4)
        return out
    out["trailer-crc32"] = (p.trailer_at, 4)
    out["trailer-text"] = (p.trailer_at + 4, None)
    return out


def _manifest_rows(doc: dict) -> list[tuple[str, str, int, int | None, dict]]:
    out = []
    for kind, sec in (("sealed", "sealed"), ("payload", "payload"), ("computed", "computed")):
        for e in doc.get(sec, []):
            out.append((kind, e["id"], man.num(e["start"]), man.num(e["length"]), e))
    return out


def rebase_manifest(doc: dict, new_data: bytes, *, recipe_sha256: str, recipe_file: str = "", new_meta: BaseMeta | None = None,
                    old_data: bytes | None = None, catalogue: dict[str, dict] | None = None, new_name: str = "") -> Rebase:
    """Rebase a build manifest onto a full-dump `new_data`. Region content is never read: rows are located by the new base's table."""
    bad = man.validate(doc)
    if bad:
        raise FormatError("invalid manifest: " + "; ".join(bad))
    cat = protected.load_catalogue() if catalogue is None else catalogue
    b = doc["base"]
    flash = man.num(doc["target"]["flash_bytes"])
    old_hash = man.base_sha256(doc)
    om = BaseMeta(old_hash, b.get("version"), b.get("library_id"), "full-dump", flash, b.get("family_id"))
    nm = new_meta or BaseMeta()
    new_hash = _sha(new_data)
    nm = replace(nm, sha256_image=new_hash, size=len(new_data), image_kind=_kind_of(len(new_data), flash, nm.image_kind))
    recipe = {"name": doc["name"], "kind": "manifest", "sha256": recipe_sha256, "family_id": b.get("family_id"), "bases": [old_hash]}
    unknowns = ["sealed regions are located by the new base's table and never read: their hashes are carried from the manifest, "
                "so a changed sealed region is not detected here (build with the new base to compare)",
                "trailer text and fill lengths are carried; the tiling check below decides whether they still fit",
                "verifiers and the emulator judge were not run: they need a built image (build, then attest)"]
    try:
        lay = _layout_regions(new_data)
        layout_err = None
    except MstarfwError as e:
        lay, layout_err = {}, str(e)
    nm = replace(nm, signature_family=(lambda s: s.family if s else "none")(image_preflight.signature_shape(new_data)))
    if not b.get("family_id"):
        recipe["family_id"] = None
    fam, _ = _family_gate(b.get("family_id") or "", None, nm, om, new_data, old_data, None)
    kind_ok = nm.image_kind == "full-dump"
    gates = [fam, _gate("image-kind", kind_ok, "a manifest rebases onto a full dump" if kind_ok else
                        f"a manifest needs a full-dump base (image_kind {nm.image_kind}, {len(new_data):#x} bytes against flash_bytes {flash:#x})")]
    doc_out = _skeleton(recipe, om, nm, gates)
    doc_out["unknowns"] = unknowns
    if layout_err:
        gates.append(_gate("layout", False, f"the new base does not parse: {layout_err}"))
        gates.append(_gate("protected", True, "not evaluated"))
        return _finish(doc_out, None, None)
    if fam["status"] == "fail" or not kind_ok:
        gates.append(_gate("layout", True, "not evaluated: an earlier gate failed"))
        gates.append(_gate("protected", True, "not evaluated: an earlier gate failed"))
        return _finish(doc_out, None, None)

    new_doc = copy.deepcopy(doc)
    new_doc["base"] = {"family_id": b.get("family_id") or nm.family_id or "", "version": nm.version or b.get("version", ""), "sha256_image": new_hash,
                       "library_id": nm.library_id or b.get("library_id", "")}
    if not all(new_doc["base"].values()):
        raise FormatError("the new base needs family_id, version and library_id (the manifest's own are used when the new base gives none)")
    if new_name:
        new_doc["name"] = new_name
    index = {sec: {e["id"]: e for e in new_doc.get(sec, [])} for sec in ("sealed", "payload", "computed")}
    rows, ids_old = [], set()
    for kind, rid, start, length, e in _manifest_rows(doc):
        ids_old.add(rid)
        at = lay.get(rid)
        anchor_row = {"kind": "partition" if rid.startswith("partition-") else "field", "score": None, "window_sha256_16_old": None, "window_sha256_16_new": None}
        if at is None:
            cls, ns, nl = "missing", None, None
        else:
            ns, nl = at[0], (at[1] if at[1] is not None else length)
            same_len = at[1] is None or at[1] == length
            if ns == start and same_len:
                cls = "unchanged-location"
            elif kind == "sealed" or (kind == "payload" and e.get("source") != "base"):
                cls = "changed-context"  # a sealed blob or an authored payload does not move or resize without a human
            else:
                cls = "moved"
        if cls in ("unchanged-location", "moved"):
            tgt = index[kind][rid]
            tgt["start"], tgt["length"] = man.hx(ns), man.hx(nl)
            if rid == "trailer-text" and "signature" in tgt:
                tgt["signature"]["signed_range"] = ["0x0", man.hx(ns)]
        rows.append({"id": rid, "target": kind, "old_offset": man.hx(start), "new_offset": _hx(ns), "delta": None if ns is None else ns - start, "class": cls,
                     "anchor": anchor_row, "old_bytes_at_new_site": "n/a", "protected": "hdcp" if rid in {f"partition-{i:04x}" for i in protected.hdcp_partition_ids()} else "none"})
    for rid in sorted(set(lay) - ids_old):  # a region the manifest does not know: the manifest cannot be carried over by itself
        rows.append({"id": rid, "target": "new-region", "old_offset": None, "new_offset": man.hx(lay[rid][0]), "delta": None, "class": "changed-context",
                     "anchor": {"kind": "partition" if rid.startswith("partition-") else "field", "score": None, "window_sha256_16_old": None, "window_sha256_16_new": None},
                     "old_bytes_at_new_site": "n/a", "protected": "none"})
    doc_out["patches"] = rows
    for row in rows:
        doc_out["counts"][row["class"]] += 1

    # layout gate: after the carried-over updates the regions must still tile the flash
    regs = [reg.Region(e["id"], kind, man.num(e["start"]), man.num(e["start"]) + man.num(e["length"]), "", None)
            for kind in ("sealed", "payload", "computed") for e in new_doc.get(kind, [])]
    regs += [reg.Region(f"fill-{man.num(f['start']):x}", reg.FILL, man.num(f["start"]), man.num(f["end"]), "", None) for f in new_doc.get("fill", [])]
    tiling = [] if doc_out["counts"]["missing"] or doc_out["counts"]["changed-context"] else reg.tiling_problems(regs, len(new_data))
    gates.append(_gate("layout", not tiling, "the regions tile the new base" if not tiling else "; ".join(tiling[:4])))

    # protected domains, on the regions whose bytes are not carried from the base
    family, rs, basis = protected.ranges_for_image(new_hash)
    images = None
    if basis == "rule":  # an unlisted new base: the ranges of the listed images with its layout
        family, rs, images = protected_layout.match(new_data)
    flash_ranges = [r for r in rs if r.space == "flash" and r.domain in protected.DOMAINS]
    ids = protected.hdcp_partition_ids()
    appr = protected.Approval.parse_all(doc.get("approvals", []))
    family = family or ""
    valid = {a.row for a in appr if protected.approval_problem(a, cat, family) is None}
    prob = []
    for kind, sec in (("payload", "payload"), ("computed", "computed")):
        for e in new_doc.get(sec, []):
            if kind == "payload" and e.get("source") == "base":
                continue
            s0 = man.num(e["start"])
            s1 = s0 + man.num(e["length"])
            if images == []:
                prob.append(f"{e['id']}: the new base is not listed and has the layout of no listed image")
            if e["id"].startswith("partition-") and int(e["id"].split("-")[1], 16) in ids:
                prob.append(f"{e['id']}: HDCP partition id; no override")
            for r in flash_ranges:
                lo, hi = r.span(len(new_data))
                if s0 < hi and lo < s1 and (r.domain == "hdcp" or r.catalogue_row not in valid):
                    prob.append(f"{e['id']}: {r.domain} range {r.id}" + ("" if r.domain == "hdcp" else " without a valid approval"))
    gates.append(_gate("protected", not prob, "no authored region touches a protected range of the new base" if not prob else "; ".join(sorted(prob))))

    stop = _outcome(doc_out["counts"], gates)
    if stop:
        doc_out["outcome"] = stop
        return _finish(doc_out, None, None)
    text = json.dumps(new_doc, indent=1) + "\n"
    doc_out["outcome"] = "manifest-written"
    return _finish(doc_out, text, {"file": recipe_file, "sha256": _sha(text.encode())})

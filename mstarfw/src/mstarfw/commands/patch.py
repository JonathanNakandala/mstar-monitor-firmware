"""`mstarfw patch apply|check|revert|list|diff`: declarative TOML patches. File in, file out; never contacts a monitor."""

from __future__ import annotations

import hashlib
import zlib
from dataclasses import replace
from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.errors import MstarfwError, RefusedError
from mstarfw.image import anchor as anchor_mod
from mstarfw.image import identify as ident_mod
from mstarfw.image import emulator_only, patchfile, patchrun, preflight, shingle
from mstarfw.image.model import FirmwareImage
from mstarfw.report import Report, Table

PATCH_DIR = Path(__file__).resolve().parents[3] / "patches"
_SEV = {preflight.PASS: "ok", preflight.WARN: "warn", preflight.FAIL: "fail", preflight.SKIP: "info"}
TRAILER_WARNING = ("any content edit recomputes the trailer CRC-32 in the sector at 0x2c2000 (Dell); the USB flasher refuses that sector, "
                   "so this image cannot be written over USB (preflight write-plan FAILs against the original) and needs an external programmer [C]")

PATCH_ARG = typer.Argument(..., help="a patch file, or the name of one in mstarfw/patches/")
IMAGE_ARG = typer.Argument(..., help="firmware image (file in; never modified)")
ACK = typer.Option(False, "--acknowledge-signature", help="allow an image that carries a signature-looking trailer (it will not verify after an edit)")
INCOMPLETE = typer.Option(False, "--allow-incomplete", help="allow a patch whose 'requires' list is not carried by the patch file")
ANCHOR_THRESHOLD = typer.Option(anchor_mod.DEFAULT_THRESHOLD, "--anchor-threshold",
                                help="confidence an edit's anchor (image/shingle.py) must reach to relocate it when its stored offset no longer holds 'old'")
FORCE_ANCHOR = typer.Option(False, "--force", help="relocate an edit by anchor even below --anchor-threshold (the old bytes must still match at the "
                            "relocated site; this never bypasses that guard)")


def resolve(arg: str) -> Path:
    p = Path(arg)
    if p.is_file():
        return p
    for cand in (PATCH_DIR / arg, PATCH_DIR / f"{arg}.toml"):
        if cand.is_file():
            return cand
    raise RefusedError(f"no patch file {arg!r} (looked at the path and in {PATCH_DIR})")


def _hx(v: int, width: int) -> str:
    return f"{v:#0{2 * width + 2}x}" if v >= 0 else "-"


def build_report(cmd: str, path: Path, o: patchrun.Outcome, wrote: Path | None, dry: bool,
                 relocations: list[anchor_mod.Relocation] = ()) -> Report:
    p = o.patch
    verb = {"check": "dry run", "apply": "applied", "revert": "reverted"}[cmd]
    rep = Report(f"patch {cmd}", f"{p.name}{' (inverse)' if p.reverse else ''}: {verb} on {path}: preflight {o.verdict}", subject=str(path),
                 result=f"result: preflight {o.verdict}")
    if relocations:
        rep.section("Patch anchoring", "stored offset did not hold the old bytes for these edit(s); shingle anchor relocation was attempted "
                   "(image/shingle.py)").tables.append(
            Table(["#", "target", "stored offset", "found offset", "score", "rebased", "reason"],
                  [[r.n, r.target, f"{r.stored_offset:#x}", "-" if r.found_offset is None else f"{r.found_offset:#x}", f"{r.score:.2f}",
                    "yes" if r.rebased else "no", r.reason] for r in relocations]))
        if any(not r.rebased for r in relocations):
            rep.add("warn", "anchor-not-applied", "at least one edit could not be safely rebased by anchor (score below threshold, or the old "
                    "bytes are not at the best-scoring site): pass --force to relocate below threshold, or review the patch", "[I]")
    warning = TRAILER_WARNING if any(f.field == "trailer-crc32" for f in o.fixups) else None  # a file may not use that field (Dell UP3218K)
    if warning:
        rep.add("warn", "trailer-crc32", warning, "[C]", "0x2c2000")
    rep.add("info", "reason", f"{p.reason} (evidence {p.evidence})", p.evidence)
    if o.sig_ack:
        rep.add("warn", "signature", f"acknowledged a {o.sig_ack}-character signature-looking trailer string [I]: left byte-identical, never recomputed; "
                "a verifier that checks it will reject the edited image", "[I]")
    if any(e.target == "app" for e in p.edits):
        rep.add("info", "boot-range", "the application lies inside the boot-checked range: the descriptor CRC-32 was recomputed by the writer, and "
                "preflight boot-range compares that range byte for byte with the original, so it FAILs for any application edit [I]", "[I]")
    for c in o.checks:
        rep.add(_SEV[c.status], f"preflight:{c.id}", f"{c.status}: {c.detail}", c.evidence)
    rep.section("Applies to").tables.append(Table(["check", "result", "detail"], [[a.what, "ok" if a.ok else "MISMATCH", a.detail] for a in o.applies]))
    rep.section("Edits", "offsets are in the decoded target; hex shown is from the patch file, never from the image").tables.append(
        Table(["#", "target", "offset", "bytes", "old sha256", "new sha256", "old", "new", "evidence"],
              [[r.n, r.target, f"{r.offset:#x}", r.length, r.old_sha, r.new_sha, r.old_hex, r.new_hex, r.evidence] for r in o.rows]))
    rep.section("Checksum fix-ups", "stored values changed in the written image (partition CRC-16, descriptor boot CRC-32, trailer CRC-32)").tables.append(
        Table(["field", "where", "file offset", "old", "new"], [[f.field, f.label, f"{f.offset:#x}", _hx(f.old, f.width), _hx(f.new, f.width)] for f in o.fixups]))
    if p.requires:
        rep.notes.append("requires (not carried by this patch file): " + "; ".join(p.requires))
    rep.notes.append(f"16-bit byte sum (the Dell updater's file sum): {o.sum16[0]:#06x} -> {o.sum16[1]:#06x}")
    rep.notes.append("preflight ran against the original image; run `mstarfw preflight OUT --reference ORIGINAL` for the full table")
    if warning:
        rep.notes.append("IMPORTANT: " + warning)
    rep.notes.append(("dry run: nothing was written" if dry else f"wrote {wrote}") + "; nothing was sent to any monitor")
    rep.data = {"patch": p.name, "direction": "revert" if p.reverse else "apply", "verdict": o.verdict, "written": str(wrote) if wrote else None,
                "applies": [a.__dict__ for a in o.applies], "edits": [r.__dict__ for r in o.rows], "fixups": [f.__dict__ for f in o.fixups],
                "checks": [c.as_dict() for c in o.checks], "trailer_crc32_warning": warning, "sum16": {"old": o.sum16[0], "new": o.sum16[1]},
                "anchoring": [r.__dict__ for r in relocations]}
    return rep


def _go(cmd: str, patch_arg: str, image: Path, out: Path | None, member: str | None, ack: bool, incomplete: bool, fmt: str,
        as_json: bool, report_out: Path | None, quiet: bool, no_color: bool, anchor_threshold: float, force_anchor: bool) -> None:
    j = as_json or fmt == "json"
    wrote = None
    relocations: list[anchor_mod.Relocation] = []
    with handled(j):
        pf = patchfile.load(resolve(patch_arg))
        if cmd == "revert":
            pf = pf.inverse()
        if pf.requires and cmd != "check" and not incomplete:
            raise RefusedError(f"patch {pf.name!r} needs things this file does not carry: " + "; ".join(pf.requires)
                               + ". Applying it alone would leave hooks pointing at code that is not there. Pass --allow-incomplete only if you supply them")
        data = ident_mod.read_firmware(image, member)
        pf, relocations = anchor_mod.rebase(pf, data, threshold=anchor_threshold, force=force_anchor)
        bad = [r for r in relocations if not r.rebased]
        if bad:
            raise RefusedError("the stored offset does not hold the old bytes, and anchor relocation did not resolve every edit: "
                               + "; ".join(f"edit {r.n} ({r.target} at {r.stored_offset:#x}): {r.reason}" for r in bad))
        o = patchrun.run(data, pf, acknowledge_signature=ack or cmd == "check")
        if cmd != "check":
            if out is None:
                raise RefusedError("--out FILE is required (a NEW file; the input is never modified)")
            if out.exists():
                raise RefusedError(f"{out} exists; never overwritten")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(o.out)
            wrote = out
    rep = build_report(cmd, image, o, wrote, cmd == "check", relocations)
    emulator_only.mark(rep, data, o.out)
    if cmd == "check" and o.sig_ack and not ack:
        rep.add("warn", "needs-acknowledge", "apply will additionally need --acknowledge-signature for this image", "[I]")
    if cmd == "check" and pf.requires:
        rep.add("warn", "incomplete", "apply will refuse without --allow-incomplete: " + "; ".join(pf.requires), "[C]")
    emit(rep, fmt=fmt, as_json=as_json, out=report_out, quiet=quiet, no_color=no_color, exit_code=1 if o.verdict == "NO-GO" else 0)


def check_cmd(patch: str = PATCH_ARG, image: Path = IMAGE_ARG, member: str = typer.Option(None, help="member of a ZIP"), ack: bool = ACK,
              incomplete: bool = INCOMPLETE, anchor_threshold: float = ANCHOR_THRESHOLD, force: bool = FORCE_ANCHOR, fmt: str = FORMAT,
              as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Dry run: applicability, the diff (offsets, lengths, hashes), checksum fix-ups and the preflight verdict. Writes nothing.

    Access: reads files only.
    """
    _go("check", patch, image, None, member, ack, incomplete, fmt, as_json, out, quiet, no_color, anchor_threshold, force)


def apply_cmd(patch: str = PATCH_ARG, image: Path = IMAGE_ARG, to: Path = typer.Option(None, "--to", help="the NEW image file to write"),
              member: str = typer.Option(None, help="member of a ZIP"), ack: bool = ACK, incomplete: bool = INCOMPLETE,
              anchor_threshold: float = ANCHOR_THRESHOLD, force: bool = FORCE_ANCHOR, fmt: str = FORMAT,
              as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Apply a patch into a NEW image (--to), recompute checksums, run preflight against the original. Refuses on any old-bytes mismatch
    (after trying anchor relocation for an edit whose stored offset no longer holds 'old'; see `mstarfw patch anchor`).

    Access: reads files; writes a new image to --to. Flashes nothing.
    """
    _go("apply", patch, image, to, member, ack, incomplete, fmt, as_json, out, quiet, no_color, anchor_threshold, force)


def revert_cmd(patch: str = PATCH_ARG, image: Path = IMAGE_ARG, to: Path = typer.Option(None, "--to", help="the NEW image file to write"),
               member: str = typer.Option(None, help="member of a ZIP"), ack: bool = ACK, incomplete: bool = INCOMPLETE,
               anchor_threshold: float = ANCHOR_THRESHOLD, force: bool = FORCE_ANCHOR, fmt: str = FORMAT,
               as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Revert: apply the inverse patch (old and new swapped) with the same guards; apply then revert restores the original bytes.

    Access: reads files; writes a new image to --to. Flashes nothing.
    """
    _go("revert", patch, image, to, member, ack, incomplete, fmt, as_json, out, quiet, no_color, anchor_threshold, force)


def list_cmd(directory: Path = typer.Option(None, "--dir", help="directory of patch files (default: mstarfw/patches)"),
             image: Path = typer.Option(None, "--image", help="also say whether each patch applies to this image"),
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """List the patch files and, with --image, whether each applies (or is already applied).

    Access: reads files only.
    """
    d = directory or PATCH_DIR
    rows, data, img = [], None, None
    with handled(as_json or fmt == "json"):
        if image is not None:
            data = ident_mod.read_firmware(image)
            img = FirmwareImage.parse(data)
        for f in sorted(d.glob("*.toml")):
            try:
                pf = patchfile.load(f)
            except MstarfwError as e:
                rows.append([f.name, "-", "-", "-", f"INVALID: {e}", ""])
                continue
            state = ""
            if img is not None:
                state = "not for this image" if any(not a.ok for a in patchrun.applicability(img, data, pf)) else _state(img, pf)
            rows.append([f.name, pf.name, pf.evidence, len(pf.edits), ("needs: " + "; ".join(pf.requires))[:60] if pf.requires else "self-contained", state])
    rep = Report("patch list", f"{len(rows)} patch file(s) in {d}", subject=str(d))
    rep.section("Patches").tables.append(Table(["file", "name", "evidence", "edits", "requires", "state"], rows))
    rep.data = {"patches": [dict(zip(["file", "name", "evidence", "edits", "requires", "state"], r)) for r in rows]}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def diff_runs(a: bytes, b: bytes, merge: int = 8) -> list[tuple[int, int]]:
    """[start, end) runs where equal-length `a` and `b` differ; runs closer than `merge` equal bytes are joined."""
    runs: list[list[int]] = []
    n = len(a)
    for base in range(0, n, 4096):
        if a[base:base + 4096] == b[base:base + 4096]:
            continue
        for i in range(base, min(base + 4096, n)):
            if a[i] != b[i]:
                if runs and i - runs[-1][1] <= merge:
                    runs[-1][1] = i + 1
                else:
                    runs.append([i, i + 1])
    return [(x, y) for x, y in runs]


def _short(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:12]


def diff_images(da: bytes, db: bytes, *, merge: int = 8, name: str | None = None, files: tuple[str, str] = ("A", "B")) -> dict:
    """What `patch diff` reports: the same-length byte runs of the application and every non-opaque partition (edits a patch file can
    express), and what a patch can never carry (boot and PM area, trailer and signature string, opaque partitions, length changes).
    Pure and offline; the `toml` entry is the text of a patch file that turns A into B (checksums are the writer's to recompute)."""
    ia, ib = FirmwareImage.parse(da), FirmwareImage.parse(db)
    edits: list[dict] = []
    targets: dict[str, dict] = {}
    skipped: list[dict] = []

    def one(target: str, ca: bytes | None, cb: bytes | None) -> None:
        if ca is None or cb is None:
            skipped.append({"target": target, "why": "present in only one image"})
        elif len(ca) != len(cb):
            skipped.append({"target": target, "why": f"length differs ({len(ca)} vs {len(cb)}): a patch edit keeps the length", "length_a": len(ca), "length_b": len(cb)})
        else:
            runs = diff_runs(ca, cb, merge)
            if not runs:
                return
            targets[target] = {"length": len(ca), "runs": len(runs), "bytes": sum(y - x for x, y in runs), "crc32_a": zlib.crc32(ca)}
            for x, y in runs:
                edits.append({"target": target, "offset": x, "length": y - x, "old_sha256_12": _short(ca[x:y]), "new_sha256_12": _short(cb[x:y]),
                              "old": ca[x:y].hex(), "new": cb[x:y].hex()})

    one("app", ia.app.content, ib.app.content)
    pa, pb = ia.partitions, ib.partitions
    for ident in sorted(set(pa) | set(pb)):
        x, y = pa.get(ident), pb.get(ident)
        if (x is not None and x.opaque) or (y is not None and y.opaque):
            same = x is not None and y is not None and x.blob() == y.blob()
            if not same:
                skipped.append({"target": f"{ident:04x}", "why": "opaque partition (never edited by a patch); stored hash "
                                f"{_short(x.blob()) if x else '-'} -> {_short(y.blob()) if y else '-'}"})
            continue
        one(f"{ident:04x}", None if x is None else x.content, None if y is None else y.content)
    if ia.head != ib.head:
        skipped.append({"target": "boot", "why": "the boot, power-management and descriptor area differs: never edited by a patch", "sha256_12": [_short(ia.head), _short(ib.head)]})
    if ia.rest != ib.rest:
        skipped.append({"target": "trailer", "why": "the trailer CRC-32 and the string after it differ: recomputed by the writer or carried stale, never a patch edit",
                        "sha256_12": [_short(ia.rest), _short(ib.rest)]})
    sig = {"a": None, "b": None}
    for k, d in (("a", da), ("b", db)):
        f = preflight.signature_shape(d)
        sig[k] = None if f is None else {"family": f.family, "signature_at": f.signature_at, "tail_sha256_16": f.tail_sha256_16}
    ident_name = name or f"diff-{_short(da)}-{_short(db)}"
    out = {"files": list(files), "a_sha256": hashlib.sha256(da).hexdigest(), "b_sha256": hashlib.sha256(db).hexdigest(), "identical": da == db, "merge": merge,
           "targets": targets, "edits": edits, "skipped": skipped, "signature": sig, "name": ident_name, "family": patchrun.soc_of(ia)}
    return out


def diff_toml(d: dict, *, max_edits: int = 2000) -> str:
    """The patch file text for a `diff_images` result (validated by reading it back); refuses when nothing is expressible, the family is
    unknown or there are more than `max_edits` edits."""
    if not d["edits"]:
        raise RefusedError("nothing to express: the images have no same-length difference in the application or a non-opaque partition")
    if d["family"] is None:
        raise RefusedError("image A has no MST9U/MST9U4 string in its boot area: a patch file needs its [applies-to] family")
    if len(d["edits"]) > max_edits:
        raise RefusedError(f"{len(d['edits'])} edits exceed --max-edits {max_edits}; raise it or compare smaller changes")
    lines = [f'name = "{d["name"]}"', f'reason = "generated by mstarfw patch diff from {d["files"][0]} to {d["files"][1]}; review every edit before use"', 'evidence = "[C]"', "",
             "[applies-to]", f'family = "{d["family"]}"', f'image-sha256 = ["{d["a_sha256"]}"]', "", "[applies-to.target-crc32]"]
    lines += [f'"{t}" = "{v["crc32_a"]:08x}"' for t, v in d["targets"].items()]
    for e in d["edits"]:
        lines += ["", "[[edit]]", f'target = "{e["target"]}"', f'offset = {e["offset"]}', f'old = "{e["old"]}"', f'new = "{e["new"]}"', 'evidence = "[C]"']
    text = "\n".join(lines) + "\n"
    patchfile.parse(text, "patch diff")  # the file must read back
    return text


def build_diff_report(d: dict, toml_path: Path | None) -> Report:
    rep = Report("patch diff", f"{d['files'][0]} -> {d['files'][1]}: {len(d['edits'])} expressible edit(s) in {len(d['targets'])} target(s), {len(d['skipped'])} difference(s) a patch cannot carry",
                 subject=" ".join(d["files"]), result="result: identical" if d["identical"] else "result: differs")
    if d["signature"]["a"] or d["signature"]["b"]:
        rep.add("info", "signature", "signature tails: " + "; ".join(f"{k.upper()} {v['family']} at {v['signature_at']:#x} (tail hash {v['tail_sha256_16']})" if v else f"{k.upper()} none" for k, v in d["signature"].items())
                + ". Any edit inside the signed range makes the signature stale; it is carried as is, never recomputed, stripped or forged", "[I]")
    for s in d["skipped"]:
        rep.add("info" if s["target"] in ("boot", "trailer") else "warn", f"not-a-patch:{s['target']}", s["why"], "[C]")
    rep.section("Targets").tables.append(Table(["target", "length", "runs", "bytes differing"], [[t, v["length"], v["runs"], v["bytes"]] for t, v in d["targets"].items()]))
    rep.section("Edits", "bytes shown are capped at 16; the patch file carries them whole").tables.append(
        Table(["#", "target", "offset", "length", "old sha256", "new sha256", "old", "new"],
              [[i, e["target"], f"{e['offset']:#x}", e["length"], e["old_sha256_12"], e["new_sha256_12"], e["old"][:32] + ("..." if len(e["old"]) > 32 else ""),
                e["new"][:32] + ("..." if len(e["new"]) > 32 else "")] for i, e in enumerate(d["edits"][:200], 1)]))
    if len(d["edits"]) > 200:
        rep.notes.append(f"{len(d['edits']) - 200} more edits not listed here")
    rep.notes.append(f"patch file written to {toml_path}" if toml_path else "no --toml: nothing was written")
    rep.notes.append("the application is inside the boot-checked range: applying the edits recomputes the checksums (see `patch check`), and the trailer CRC-32 sector cannot go over USB [C]")
    rep.data = {k: v for k, v in d.items()} | {"toml": str(toml_path) if toml_path else None}
    return rep


def diff_cmd(a: Path = typer.Argument(..., help="the base image"), b: Path = typer.Argument(..., help="the changed image"),
             member: str = typer.Option(None, help="member of a ZIP (both)"), toml: Path = typer.Option(None, "--toml", help="write a patch file turning A into B (a NEW file)"),
             name: str = typer.Option(None, "--name", help="patch name (default diff-<A>-<B> from the hashes)"),
             merge: int = typer.Option(8, "--merge", help="join differing runs separated by at most this many equal bytes"),
             max_edits: int = typer.Option(2000, "--max-edits", help="most edits a written patch file may carry"),
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Diff two images as patch edits: application and non-opaque partitions, same length; says what a patch cannot carry. Writes nothing without --toml.

    Access: reads files; writes a patch file only with --toml.
    """
    with handled(as_json or fmt == "json"):
        d = diff_images(ident_mod.read_firmware(a, member), ident_mod.read_firmware(b, member), merge=merge, name=name, files=(a.name, b.name))
        if toml is not None:
            if toml.exists():
                raise RefusedError(f"{toml} exists; never overwritten")
            text = diff_toml(d, max_edits=max_edits)
            toml.parent.mkdir(parents=True, exist_ok=True)
            toml.write_text(text, encoding="utf-8")
    emit(build_diff_report(d, toml), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def anchor_cmd(patch: str = PATCH_ARG, image: Path = IMAGE_ARG,
               toml: Path = typer.Option(..., "--toml", help="the NEW patch file to write, with an anchor added to every edit it could be taken for"),
               member: str = typer.Option(None, help="member of a ZIP"),
               before: int = typer.Option(shingle.WINDOW_BEFORE, "--before", help="instructions of context captured before each edit"),
               after: int = typer.Option(shingle.WINDOW_AFTER, "--after", help="instructions of context captured after each edit"),
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Write a copy of PATCH with a shingle anchor (`image/shingle.py`) added to every edit whose old
    bytes are present in IMAGE at its stored offset: lets `check`/`apply`/`revert` relocate the edit later, in a
    different image, if that moved it. An edit whose old bytes are not in IMAGE is carried over unchanged (nothing
    to anchor against there).

    Access: reads files; writes a new patch file to --toml.
    """
    j = as_json or fmt == "json"
    rows: list[list[object]] = []
    pf = None
    with handled(j):
        pf = patchfile.load(resolve(patch))
        data = ident_mod.read_firmware(image, member)
        img = FirmwareImage.parse(data)
        patchfile.refuse_addresses(pf, img.desc)
        new_edits = []
        for e in pf.edits:
            content = anchor_mod.content_of(img, e.target)
            has_old = content is not None and content[e.offset:e.offset + e.length] == e.old
            if not has_old:
                rows.append([e.target, f"{e.offset:#x}", "skipped: old bytes are not at this offset in this image"])
                new_edits.append(e)
                continue
            hexa = anchor_mod.make_anchor(content, e, before=before, after=after)
            rows.append([e.target, f"{e.offset:#x}", f"anchor added ({len(shingle.Fingerprint.from_hex(hexa).skeleton)} skeleton byte(s))"])
            new_edits.append(replace(e, anchor=hexa))
        new_pf = replace(pf, edits=tuple(new_edits))
        text = patchfile.to_toml(new_pf)
        if toml.exists():
            raise RefusedError(f"{toml} exists; never overwritten")
        toml.parent.mkdir(parents=True, exist_ok=True)
        toml.write_text(text, encoding="utf-8")
    rep = Report("patch anchor", f"{pf.name}: anchors added from {image}, written to {toml}", subject=str(image))
    rep.section("Edits").tables.append(Table(["target", "offset", "result"], rows))
    rep.notes.append(f"wrote {toml}; {patch} itself was not modified")
    rep.notes.append("an anchor only helps relocate an edit later: it never changes what `old`/`new` require, and a wrong rebase is still refused "
                     "by the usual old-bytes guard")
    rep.data = {"patch": pf.name, "image": str(image), "toml": str(toml), "edits": rows}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def _state(img: FirmwareImage, pf: patchfile.PatchFile) -> str:
    """'applicable' when every edit's old bytes are there, 'already applied' when every new byte string is."""
    def has(e: patchfile.Edit, want: bytes) -> bool:
        c = patchrun._content(img, e.target)
        return c is not None and c[e.offset:e.offset + e.length] == want and (want is not e.old or e.anchor_holds(c))
    if all(has(e, e.old) for e in pf.edits):
        return "applicable"
    return "already applied" if all(has(e, e.new) for e in pf.edits) else "old bytes differ"


def register(app: typer.Typer) -> None:
    g = typer.Typer(help="Declarative TOML patches: check (dry run), apply, revert, list, diff, anchor. File in, file out; never writes to a monitor.",
                    no_args_is_help=True)
    g.command("check")(check_cmd)
    g.command("apply")(apply_cmd)
    g.command("revert")(revert_cmd)
    g.command("list")(list_cmd)
    g.command("diff")(diff_cmd)
    g.command("anchor")(anchor_cmd)
    app.add_typer(g, name="patch")

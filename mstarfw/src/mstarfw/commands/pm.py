"""`mstarfw pm info|extract|repack|diff|mirror`: the PM 8051 code banks, with every HDCP-key-shaped region masked. File in, file out, offline.

Key regions are found by discovery (image/pmdiscover.py), not by a per-family table; --key-range OFFSET:LEN adds a manual range.
The key range is never read into a file, log or report: extract writes the bank with it filled, repack splices edits into a copy of the
original image. Output shows offsets, lengths, counts, verdicts and 12-char hashes of the released (masked) bank view only. No statistic over
a key-shaped region is output; a bank after bank 0 is masked unless its bytes equal bank 0 inside the proven common region or are code-reachable;
`pm mirror` is the sealed in-memory bank comparison (counts and verdicts).
"""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.errors import MstarfwError, RefusedError
from mstarfw.image import emulator_only, fixcrc, pmbank, pmcode, preflight
from mstarfw.image import identify as ident_mod
from mstarfw.report import Report, Table

pm_app = typer.Typer(help="PM 8051 code banks: info, extract (key range masked), repack onto the original image, diff. Edits need an external programmer.",
                     no_args_is_help=True)
MEMBER = typer.Option(None, help="member of a ZIP")
KEYRANGE = typer.Option(None, "--key-range", help="mask OFFSET:LEN (PM code addresses, decimal or 0x) in every bank, in addition to what discovery finds; repeatable")


def _manual(specs) -> tuple[tuple[int, int], ...]:
    out = []
    for s in specs or []:
        try:
            o, n = (int(x, 0) for x in s.split(":"))
        except ValueError as e:
            raise RefusedError(f"--key-range {s!r}: expected OFFSET:LEN, for example 0x2528:289") from e
        if o < 0 or n <= 0 or o + n > pmcode.WINDOW:
            raise RefusedError(f"--key-range {s!r}: must lie inside the 0..{pmcode.WINDOW:#x} bank window")
        out.append((o, n))
    return tuple(out)


def _runs(runs) -> str:
    return ", ".join(f"{a:#06x}+{n}" for a, n in runs[:12]) + (f" (+{len(runs) - 12} more)" if len(runs) > 12 else "") if runs else "none"


def _info_report(path: Path, data: bytes, manual=()) -> Report:
    inf = pmcode.info(data, manual)
    rep = Report("pm info", f"{path}: {len(inf)} PM bank(s)", subject=str(path))
    if not inf:
        rep.add("fail", "no-pm-bank", "no PM bank found", "[C]")
    rep.section("Banks").tables.append(Table(["bank", "flash window", "code end", "released sha12", "key masked ranges"], [
        [b["bank"], f"{b['flash_start']:#x}-{b['flash_end']:#x}", f"{b['code_end']:#06x}", b["released_sha12"],
         ", ".join(f"{m['offset']:#06x}+{m['length']}" for m in b["masked"]) or "none known"] for b in inf]))
    for b in inf:
        rep.section(f"Bank {b['bank']} vectors").tables.append(Table(["vector", "opcode", "LJMP target"], [[v["vector"], v["opcode"], v["ljmp_target"] or "-"] for v in b["vectors"]]))
        if not b["key_range_known"]:
            rep.add("warn", "no-key-range", f"bank {b['bank']}: discovery found no key-shaped material and no other bank carries a mask; `pm extract` refuses this image because the key could end up in the file", "[I]")
    b0 = (inf[0]["flash_start"] - inf[0]["bank"] * 0x10000) if inf else 0x10080
    rep.notes.append(f"hashes are of the released (masked) 64 KiB bank view, never of a key range or an unreleased bank-1 span; bank 0 code address c is flash {b0:#x}+c, bank 1 is {b0 + 0x10000:#x}+c")
    rep.data = {"banks": inf}
    return rep


def info_cmd(path: Path = typer.Argument(..., help="firmware image or ZIP"), member: str = MEMBER, key_range: list[str] = KEYRANGE, fmt: str = FORMAT,
             as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Locate the PM banks: flash windows, code end, hashes, interrupt vectors, masked key ranges.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        data = ident_mod.read_firmware(path, member)
        rep = _info_report(path, data, _manual(key_range))
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def extract_cmd(path: Path = typer.Argument(..., help="firmware image or ZIP"), outdir: Path = typer.Argument(..., help="a NEW directory for pm.json and pm_bank<N>.bin"),
                key_range: list[str] = KEYRANGE, member: str = MEMBER,
                fmt: str = FORMAT, as_json: bool = JSON, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Write each PM bank (file offset == 8051 code address) with the HDCP key range filled by the fill byte, plus a pm.json sidecar.
    The files are for reading and for `pm repack`: with code blanked in the later banks they do not run on their own.
    An image whose key range is not known is refused: nothing is written, and no option changes that.

    Access: reads files; writes bank files and pm.json into OUTDIR.
    """
    j = as_json or fmt == "json"
    with handled(j):
        data = ident_mod.read_firmware(path, member)
        manual = _manual(key_range)
        bs = pmcode.banks(data, manual)
        doc, files = pmcode.sidecar(data, bs, path.name, manual)
        targets = {outdir / k: v for k, v in files.items()} | {outdir / "pm.json": (json.dumps(doc, indent=2) + "\n").encode()}
        clash = [str(t) for t in targets if t.exists()]
        if clash:
            raise RefusedError(f"{', '.join(clash)} exists; never overwritten")
        outdir.mkdir(parents=True, exist_ok=True)
        for t, v in targets.items():
            t.write_bytes(v)
    rep = Report("pm extract", f"{path}: wrote {len(files)} masked PM bank file(s) to {outdir}", subject=str(path))
    rep.section("Files").tables.append(Table(["file", "bytes", "masked file sha12", "key masked bytes", "bank-level withheld (bytes / ranges)", "mirror"],
        [[b["file"], pmcode.WINDOW, b["masked_file_sha12"], b["key_masked_bytes"],
          f"{b['bank_policy']['withheld_bytes']} / {b['bank_policy']['withheld_ranges']}" if b["bank_policy"] else "none (bank 0)",
          b["bank_policy"]["mirror"]["verdict"] if b["bank_policy"] else "-"] for b in doc["banks"]]))
    rep.add("info", "masked", f"{sum(len(b['masked']) for b in doc['banks'])} key-shaped range(s) found by discovery or given, filled with {doc['fill_byte']:#04x} (offsets in the table); the key bytes were never written", "[I]")
    for b in doc["banks"]:
        if b["bank_policy"] and b["bank_policy"]["withheld_bytes"]:
            rep.add("info", "bank-level-mask", f"bank {b['bank']}: {b['bank_policy']['withheld_bytes']} byte(s) in {b['bank_policy']['withheld_ranges']} range(s) are masked: not equal to bank 0 and not "
                    f"code-reachable (mirror verdict {b['bank_policy']['mirror']['verdict']}, {b['bank_policy']['mirror']['differing_offsets']} differing offset(s) in the common region, Dell reference "
                    f"{pmbank.DELL_REFERENCE}); ranges are in pm.json", "[I]")
    blank = sum(b["key_masked_bytes"] + (b["bank_policy"]["withheld_bytes"] if b["bank_policy"] else 0) for b in doc["banks"])
    rep.notes.append(f"the files are for reading and for `pm repack`, not for running: {blank} byte(s) are blanked, program code among them where a bank is only partly released, "
                     "so do not expect them to start on their own. File offset = 8051 code address")
    rep.data = {"sidecar": doc}
    emit(rep, fmt=fmt, as_json=as_json, quiet=quiet, no_color=no_color)


def repack_cmd(indir: Path = typer.Argument(..., help="directory from `pm extract` holding pm.json and the edited bank files"),
               out: Path = typer.Argument(..., help="the NEW image to write"), base: Path = typer.Option(..., "--base", help="the ORIGINAL image the extract came from"),
               member: str = MEMBER, fmt: str = FORMAT, as_json: bool = JSON, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Splice the edited banks into a copy of --base (key bytes stay in place), recompute the trailer CRC-32, run preflight, print the programmer warning.

    Access: reads files; writes a new image to OUT. Flashes nothing.
    """
    j = as_json or fmt == "json"
    with handled(j):
        doc = pmcode.load_sidecar((indir / "pm.json").read_text())
        base_data = ident_mod.read_firmware(base, member)
        edited = {it["bank"]: (indir / it["file"]).read_bytes() for it in doc["banks"] if (indir / it["file"]).exists()}
        if not edited:
            raise RefusedError(f"no pm_bank<N>.bin files in {indir}")
        pmcode.check_covered(base_data, doc)
        sp = pmcode.splice(base_data, doc, edited)
        try:
            res = fixcrc.fix(sp.data)
        except MstarfwError as e:
            raise RefusedError(f"cannot recompute the trailer CRC-32 ({e}); nothing written") from e
        checks = preflight.run(res.data, reference=base_data)
        if out.exists():
            raise RefusedError(f"{out} exists; never overwritten")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(res.data)
    changed = sum(r["bytes"] for r in sp.changed)
    rep = Report("pm repack", f"{out}: {changed} PM code byte(s) changed in {len(sp.changed)} bank(s)" + ("; trailer CRC-32 recomputed" if res.changes else "; image identical to the base"), subject=str(base))
    rep.section("Changed code").tables.append(Table(["bank", "bytes", "runs (code address+length)"], [[r["bank"], r["bytes"], _runs(r["runs"])] for r in sp.changed]))
    rep.section("Checksum changes").tables.append(Table(["field", "offset", "old", "new"], [[c.field, f"{c.offset:#x}", f"{c.old:#x}", f"{c.new:#x}"] for c in res.changes]))
    rep.section("Preflight against the original").tables.append(Table(["check", "status", "detail"], [[c.id, c.status, c.detail] for c in checks]))
    for c in checks:
        if c.status == preflight.FAIL:
            expected = c.id == "write-plan" and changed
            rep.add("warn" if expected else "fail", c.id, f"{c.status}: {c.detail}" + (" (expected for any PM edit)" if expected else ""), c.evidence)
    if changed and emulator_only.note(base_data) is None:
        rep.add("warn", "needs-programmer", pmcode.LOUD, "[I]")
    rep.notes.append("signatures, Secure R2, HDCP partitions and the key bytes in the PM banks were not read into any file or this report; the output is the base image plus your edits")
    rep.data = {"changed": sp.changed, "checks": [c.as_dict() for c in checks], "written": str(out), "needs_external_programmer": bool(changed)}
    emulator_only.mark(rep, base_data, res.data)
    emit(rep, fmt=fmt, as_json=as_json, quiet=quiet, no_color=no_color)


def diff_cmd(a: Path = typer.Argument(..., help="first firmware image or ZIP"), b: Path = typer.Argument(..., help="second firmware image or ZIP"), member: str = MEMBER,
             key_range: list[str] = KEYRANGE, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Compare the PM banks of two images: differing code-address runs outside the key ranges, and whether each masked range is equal (never its bytes).

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        da, db = ident_mod.read_firmware(a, member), ident_mod.read_firmware(b, member)
        res = pmcode.diff(da, db, _manual(key_range))
    total = sum(r["bytes"] for r in res)
    rep = Report("pm diff", f"{a} vs {b}: {total} differing PM code byte(s) outside key ranges", subject=f"{a} {b}")
    rep.section("Banks").tables.append(Table(["bank", "present in", "differing bytes", "runs", "masked ranges"], [
        [r["bank"], r["present_in"], r["bytes"], _runs(r["runs"]), "; ".join(f"{m['offset']:#06x}+{m['length']} {'equal' if m['equal'] else 'differs'}" for m in r["masked"]) or "none"] for r in res]))
    for r in res:
        if not r.get("key_range_known", True):
            rep.add("warn", "no-key-range", f"bank {r['bank']}: discovery found no key-shaped material, the comparison covers every byte (offsets only are shown)", "[I]")
    rep.data = {"banks": res}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def mirror_cmd(paths: list[Path] = typer.Argument(..., help="one or more firmware images"), member: str = MEMBER,
               offsets: bool = typer.Option(False, "--offsets", help="also list the runs of differing code addresses and the reachable and withheld ranges (positions only)"),
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Sealed bank comparison: bank 1 against bank 0 in memory over the common region, the key masks as the mask in both. Prints a verdict and counts only.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        rows = []
        for p in paths:
            data = ident_mod.read_firmware(p, member)
            for b in pmcode.banks(data):
                if b.policy:
                    rows.append((p, b))
    rep = Report("pm mirror", f"{len(paths)} image(s): {len(rows)} bank(s) compared with bank 0", subject=" ".join(str(x) for x in paths))
    rep.section("Mirror test").tables.append(Table(["image", "bank", "verdict", "common region end", "offsets compared", "differing offsets", "Dell reference", "agreement bytes (all blocks)", "key masks carried"], [
        [p.name[:40], b.index, b.policy.mirror.verdict, f"{b.policy.mirror.common_end:#06x}", b.policy.mirror.compared, b.policy.mirror.differing, pmbank.DELL_REFERENCE,
         sum(y - x for x, y in b.policy.mirror.agree), sum(1 for m in b.masks if "carried from bank" in m[2])] for p, b in rows]))
    rep.section("Bank-level masking").tables.append(Table(["image", "bank", "used bytes", "released", "withheld", "withheld ranges", "far-call stubs", "reachable ranges", "reader-named targets"], [
        [p.name[:40], b.index, b.policy.used, b.policy.released, sum(n for _, n, _ in b.policy.withheld), len(b.policy.withheld), b.policy.stubs, len(b.policy.allow), b.policy.named]
        for p, b in rows]))
    for p, b in rows:
        v = b.policy.mirror
        if v.verdict == "mirrored":
            rep.add("info", "mirrored", f"{p.name} bank {b.index}: equal to bank 0 outside {v.differing} offset(s) in the common region (Dell: {pmbank.DELL_REFERENCE}); the bank-0 key mask address applies to this bank", "[I]")
        else:
            rep.add("warn", v.verdict, f"{p.name} bank {b.index}: verdict {v.verdict} ({v.differing} differing offset(s); a mirrored bank has at most {pmbank.MIRROR_MAX}); the carried key mask is not proven to cover this bank's key, "
                    "so everything not equal to bank 0 or code-reachable stays masked", "[I]")
    rep.notes += ["sealed channel: the banks are compared in memory; only counts, verdicts and offsets leave the tool, never a byte, hash or statistic of a key mask or of bank 1",
                  "the key masks are the mask in both banks; a differing byte count near the Dell's means the same structure, a large one means bank 1 holds something else in the common region"]
    rep.data = {"banks": [{"image": str(p), "bank": b.index, "policy": b.policy.as_dict(offsets)} for p, b in rows]}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    pm_app.command("info")(info_cmd)
    pm_app.command("extract")(extract_cmd)
    pm_app.command("repack")(repack_cmd)
    pm_app.command("diff")(diff_cmd)
    pm_app.command("mirror")(mirror_cmd)
    app.add_typer(pm_app, name="pm")

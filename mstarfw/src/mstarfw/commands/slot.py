"""`mstarfw slot plan|verify`: plan the dormant second boot slot of a Dell-shaped image and check one. PLANNING AND VERIFYING ONLY.

Nothing here writes a flash, arms a slot on a device or produces a file meant to be flashed: the slot image is built in memory to verify the
plan and, with --judge, written to a temporary directory for the Rust emulator only. Arming (descriptor+0x18) rewrites the sector at 0x10000, which
needs an external programmer. Logic: `image/slotplan.py`.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.io import sha256
from mstarfw.image import emurun, layout
from mstarfw.image import identify as ident_mod
from mstarfw.image import slotplan as lib
from mstarfw.report import Report, Table

slot_app = typer.Typer(help="Plan and verify the dormant second boot slot (planning only: never writes a flash, never arms a device).", no_args_is_help=True)
BANNER = "planning and verifying only: no flash is written, no slot is armed, no file intended for flashing is produced; arming needs an external programmer"
BASE = typer.Option(f"{lib.SLOT_BASE:#x}", "--base", help="flash offset of the slot descriptor sector (sector aligned, decimal or 0x hex)")
JUDGE = typer.Option(False, "--judge", help="also boot the slot image in the Rust emulator (needs the emu binary; temporary files only)")
TIMEOUT = typer.Option(emurun.DEFAULT_TIMEOUT, "--timeout", help="seconds allowed for each emu call")
MEMBER = typer.Option(None, "--member", help="member of a ZIP")


def _base(text: str) -> int:
    try:
        return int(text, 0)
    except ValueError:
        raise typer.BadParameter(f"--base expects a number, got {text!r}") from None


def _steps(rep: Report, title: str, steps: list) -> None:
    rep.section(title).tables.append(Table(["test", "what", "value", "result", "tag"], [[i, w, v, "pass" if ok else "FAIL", t] for i, w, v, ok, t in steps],
                                           caption="stage 2 second-slot tests in listing order (read from the boot code)"))


def _scenarios(data: bytes, pl: lib.Plan) -> list[tuple[str, bytes, str]]:
    """(name, armed image, expected static state) for the three judge cases; in memory only."""
    good = lib.apply(data, pl)
    bad = bytearray(good)
    bad[pl.prefix + 0x3800 + 0x100] ^= 1
    blank = bytearray(data.ljust(lib.FLASH, b"\xff"))
    struct.pack_into("<2I", blank, pl.desc_at + 0x18, pl.base, lib.FIXED_WINDOW)
    return [("good slot B", good, "good"), ("blank slot (stock free flash)", bytes(blank), "blank"), ("CRC-bad slot B", bytes(bad), "crc-bad")]


def _judge_rows(rep: Report, rows: list[tuple[str, bytes, str]], timeout: float) -> list[dict]:
    binary = emurun.locate()
    out, table = [], []
    for name, img, want in rows:
        v, j = lib.verify(img), lib.judge(img, binary, timeout)
        agree = j["reached"] and (j["slot_used"] == (v.boots == "slot B")) and v.state == want
        out.append({"case": name, "model": v.state, "expected": want, "judge": j, "agree": bool(agree)})
        table.append([name, v.state, "slot B" if j["slot_used"] else "primary", "yes" if j.get("app") else "NO", j.get("icount", "-"), j.get("dram_sha256", "-"), "yes" if agree else "NO"])
        if not agree:
            took = "slot B" if j["slot_used"] else "the primary"
            rep.add("fail", "judge-disagrees", f"{name}: static model says {v.state} (expected {want}), Rust boot took {took}" + (f" ({j['error']})" if j.get("error") else ""), "[C]")
    rep.section("Rust boot judge").tables.append(Table(
        ["case", "static model", "Rust boot took", "reaches app", "icount at 0x200100", "DRAM sha256 (16)", "agree"], table,
        caption="slot B is taken exactly when the loaded DRAM differs from the same image with descriptor+0x18 = 0; emulator only"))
    return out


def build_plan(data: bytes, subject: str, base: int, judge: bool = False, timeout: float = emurun.DEFAULT_TIMEOUT) -> Report:
    pl = lib.plan(data, base)
    rep = Report("slot plan", f"second slot at {base:#x}: P {pl.prefix:#x}, E {pl.end:#x}, CRC-32 {pl.crc:#010x}" + ("" if pl.ok else " (plan has failures)"), subject=subject)
    for lv, code, msg, tag in pl.findings:
        rep.add(lv, code, msg, tag)
    if pl.ok:
        rep.add("ok", "plan", f"slot [{base:#x}, {pl.end:#x}) fits free flash, {lib.TOOL_LIMIT - pl.end:#x} bytes below 4 MB, window {pl.window:#x}", "[C]")
    names = ["P (prefix start)", "load address", "load end", "E (end)", "reserved", "expected CRC-32", "second slot (+0x18)", "window (+0x1c)"]
    notes = ["slot prefix = base + 0x1080", "the loader jumps to 0x200100 (constant)", "load + length at prefix+0x114a", "P + length", "",
             "CRC-32 over [P, E) after the pointer edit (poly 0x04C11DB7, seed 0)", "0 in a second descriptor", "0: window from BE u32 at P+0x2008"]
    rows = [[f"+{4 * i:#x}", names[i], f"{v:#010x}", notes[i]] for i, v in enumerate(pl.words())]
    rows.append([f"{base + lib.MAGIC_OFF:#x}", "end magic", f"{lib.END_MAGIC:#010x}", "found through u32 at slot prefix+0x114e (a flash offset)"])
    rep.section("Slot descriptor").tables.append(Table(["offset", "field", "value", "note"], rows))
    rep.section("Writes (free flash, header last)").tables.append(Table(["range", "bytes", "what", "how"], [
        [f"{pl.prefix:#x}-{pl.end:#x}", pl.length, f"copy of the application prefix + stream, u32 at +0x114e = {pl.pointer:#x}", "ISP flasher policy: free flash"],
        [f"{base:#x}-{base + lib.SECTOR:#x}", lib.SECTOR, "slot descriptor + end magic: written LAST (an incomplete slot stays unused)", "free flash"]],
        caption=f"{len(pl.erase)} sector(s) read 0x00 and need an erase before programming; the rest reads 0xFF"))
    rep.section("Arming (external programmer only)").tables.append(Table(["sector", "word", "now", "after", "why not over USB"], [
        [f"{pl.desc_at:#x}", f"{pl.desc_at + 0x18:#x}", f"{pl.armed_word:#x}", f"{base:#x}",
         f"desc+0x1c must also be set to {lib.FIXED_WINDOW} in the same write; below the write floor; the sector also holds the PM 8051 bank-0 program from 0x10080 [C]; flash can only clear bits, so 0 -> offset needs a 4 KB erase"]],
        caption="disarm: erase or zero the slot descriptor sector (free flash) and the range test fails, the primary boots"))
    verdict = lib.verify(lib.apply(data, pl)) if pl.ok else None
    if verdict:
        _steps(rep, "Model check of the planned (armed) image", verdict.steps)
        if verdict.state != "good":
            rep.add("fail", "model", f"the loader model rejects the planned slot: {verdict.reason}", "[C]")
    judged = _judge_rows(rep, _scenarios(data, pl), timeout) if judge and pl.ok else []
    rep.notes += [BANNER, "[C 66a] a bad slot costs one wasted CRC pass and boots the primary; a CRC-correct slot with a bad application boots it every time (no boot counter)",
                  "[U] the trailer CRC-32 at 0x2c2260 goes stale when arming; the loader never reads it, the application and the Dell updater were not shown to ignore it",
                  "[U] reach of CPU-window reads above 0x2c2xxx and above 4 MB; whether the application reads RAM 0x201150; untested on hardware"]
    rep.data = {"sha256": sha256(data), "size": len(data), **pl.as_dict(), "armed_model": verdict.as_dict() if verdict else None, "judge": judged}
    return rep


def build_verify(data: bytes, subject: str, base: int, preview: bool, judge: bool, timeout: float) -> Report:
    digest, size = sha256(data), len(data)
    if preview:
        buf = bytearray(data.ljust(lib.FLASH, b"\xff"))
        struct.pack_into("<2I", buf, layout.scan(bytes(buf)).descriptor_at + 0x18, base, lib.FIXED_WINDOW)
        data = bytes(buf)
    v = lib.verify(data)
    rep = Report("slot verify", f"second slot: {v.state}; the loader boots {v.boots}" + (" (arming previewed in memory)" if preview else ""), subject=subject)
    rep.add({"good": "ok", "dormant": "info", "accepted-broken": "fail"}.get(v.state, "warn"), v.state, v.reason, "[C]")
    _steps(rep, "Loader tests", v.steps)
    judged: list[dict] = []
    if judge:
        if len(data) != lib.FLASH:
            rep.add("warn", "judge-size", f"the Rust judge needs a 16 MiB image, got {len(data)} bytes; skipped", "[I]")
        else:
            judged = _judge_rows(rep, [("this image", data, v.state)], timeout)
    rep.notes.append(BANNER)
    rep.data = {"sha256": digest, "size": size, "preview_armed": preview, **v.as_dict(), "judge": judged}
    return rep


@slot_app.command("plan")
def plan_cmd(path: Path = typer.Argument(..., help="a firmware image (or a ZIP with --member)"), member: Optional[str] = MEMBER, base: str = BASE, judge: bool = JUDGE,
             timeout: float = TIMEOUT, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Plan the second boot slot for IMAGE (descriptor words, CRC, end-magic pointer, writes, arming) and check the plan with the loader model; --judge also boots good, blank and CRC-bad slots in the Rust emulator. Nothing is written.

    Access: reads files; --judge also runs the emulator on temporary copies. Changes no image.
    """
    with handled(as_json or fmt == "json"):
        rep = build_plan(ident_mod.read_firmware(path, member), str(path), _base(base), judge, timeout)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@slot_app.command("verify")
def verify_cmd(path: Path = typer.Argument(..., help="a firmware image (or a ZIP with --member)"), member: Optional[str] = MEMBER, base: str = BASE,
               preview_armed: bool = typer.Option(False, "--preview-armed", help="model arming: set descriptor+0x18 to --base (and +0x1c) in memory first (the file is never changed)"),
               judge: bool = JUDGE, timeout: float = TIMEOUT, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Replay stage 2's second-slot tests on IMAGE: dormant, blank, rejected, CRC-bad or good, and which copy the loader boots. Read only.

    Access: reads files; --judge also runs the emulator on temporary copies. Changes no image.
    """
    with handled(as_json or fmt == "json"):
        rep = build_verify(ident_mod.read_firmware(path, member), str(path), _base(base), preview_armed, judge, timeout)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.add_typer(slot_app, name="slot")

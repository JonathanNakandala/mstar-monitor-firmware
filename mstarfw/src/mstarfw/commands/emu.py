"""`mstarfw emu run|scenario|compare-patch`: boot and run an image in the Rust emulator. Offline, emulator only.

Shells out to the `emu` binary (EMU_BIN, else the newest emulator-rs/target*/release/emu; never built here, exit 3 with a
hint when absent). The emulator is a pure function of the image; nothing is sent to any monitor. Logic: `image/emurun.py`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import emurun
from mstarfw.report import Report, Table

emu_app = typer.Typer(help="Run a firmware image in the Rust emulator (offline; the emulator never touches a device). "
                           "Needs the `emu` binary: set EMU_BIN or build emulator-rs (never built automatically).", no_args_is_help=True)
BANNER = "emulator only: the image is run in a model, nothing is sent to any device; the `emu` binary is never built by this tool"
EVID = "[I]"

TICKS = typer.Option(3, "--ticks", min=1, help="virtual ticks of the application to run after the boot")
EEPROM = typer.Option(None, "--eeprom", help="a 0x20000-byte I2C EEPROM image for the machine")
BLANK = typer.Option(False, "--eeprom-blank", help="an erased EEPROM")
DDC = typer.Option(None, "--ddc", help="a DDC/CI payload in hex (emulated host, never sent anywhere); repeatable")
ROW = typer.Option(emurun.DEFAULT_ROW, "--row", help="scenario row driving the UI state sequence")
NO_UI = typer.Option(False, "--no-ui", help="skip the scenario run (no UI state sequence)")
TIMEOUT = typer.Option(emurun.DEFAULT_TIMEOUT, "--timeout", help="seconds allowed for each emu call")
REPORT = typer.Option(False, "--report", help="accepted and ignored: the output is always a report")


def _settings(ticks, eeprom, blank, ddc, row, no_ui, timeout, scenario_ticks=None) -> emurun.Settings:
    return emurun.Settings(ticks=ticks, eeprom=eeprom, eeprom_blank=blank, ddc=list(ddc or []), row=None if no_ui else row,
                           scenario_ticks=scenario_ticks, timeout=timeout)


def _milestones(rep: Report, obs: dict) -> None:
    if obs.get("boot"):
        rep.section("Boot").tables.append(Table(["phase", "icount", "pc"], [[b["phase"], b["icount"], b["pc"]] for b in obs["boot"]]))


def _state(rep: Report, obs: dict) -> None:
    s = obs["state"]
    rep.section("State after run").tables.append(Table(["field", "value"], [[k, s[k]] for k in emurun.STATE_KEYS]))
    rep.notes.append(f"state hash: {obs['state_hash']}")


def _ddc(rep: Report, obs: dict) -> None:
    if obs.get("ddc"):
        rep.section("DDC replies (emulated)").tables.append(
            Table(["message", "ended", "reply", "hung at"], [[d["sent"], d["ended"], d["reply"] or "", d["hung_at"] if d["hung_at"] is not None else ""] for d in obs["ddc"]]))


def _scenario(rep: Report, sc: dict | None, title: str = "UI state sequence") -> None:
    if not sc:
        return
    sec = rep.section(f"{title} (row {sc['row']}, ended {sc['ended']}, {sc['ticks_run']} ticks)")
    sec.tables.append(Table(["tick", "ui state"], [[t, s] for t, s in sc["ui"]]))
    if not sc["strict_clean"]:
        rep.add("warn", "scenario-not-strict-clean", f"the row stopped or used unlisted registers ({sc['stop'] or len(sc['unlisted'])})", EVID)


def build_run(obs: dict, st: emurun.Settings) -> Report:
    sc = obs.get("scenario")
    rep = Report("emu run", f"{obs['state']['phase']} at pc {obs['state']['pc']:#x} after {st.ticks} ticks, icount {obs['state']['icount']}", subject=obs["image"])
    rep.notes.append(BANNER)
    _milestones(rep, obs)
    _state(rep, obs)
    _scenario(rep, sc)
    _ddc(rep, obs)
    for d in obs.get("ddc", []):
        if d["hung_at"] is not None or d["ended"] != "replied":
            rep.add("info", "ddc-no-reply", f"message {d['sent']}: {d['ended']}", EVID)
    if not obs.get("boot") or obs["boot"][-1]["phase"] != "app":
        rep.add("warn", "no-app-entry", "the boot did not reach the application entry", EVID)
    rep.data = obs
    rep.result = f"state hash {obs['state_hash']}"
    return rep


def build_compare(a: dict, b: dict, d: dict) -> Report:
    differs = emurun.has_diff(d)
    rep = Report("emu compare-patch", "images differ in emulated behaviour" if differs else "no emulated difference", subject=f"{a['image']} vs {b['image']}")
    rep.notes += [BANNER, "both images were booted with identical settings", f"state hash A: {a['state_hash']}", f"state hash B: {b['state_hash']}"]
    for key, title, cols in (("boot", "Boot milestones", ["phase", "A", "B"]), ("state", "State record", ["field", "A", "B"]),
                             ("ddc", "DDC replies", ["message", "A", "B"]), ("registers", "Registers served to the firmware (reads/writes)", ["register", "A", "B"])):
        if d[key]:
            rep.section(title).tables.append(Table(cols, d[key]))
            rep.add("warn", f"{key}-differs", f"{len(d[key])} difference(s) in {title.lower()}", EVID)
    if d["ui"]:
        rep.section("UI state sequence").tables.append(Table(["image", "sequence (tick, state)"], [["A", d["ui"][0]], ["B", d["ui"][1]]]))
        rep.add("warn", "ui-differs", "the UI state sequences differ", EVID)
    if not a.get("scenario"):
        rep.notes.append("UI sequence and register comparison skipped (--no-ui); the hash covers the state only")
    rep.data = {"a": a, "b": b, "diff": d, "differs": differs}
    rep.result = "differs" if differs else "identical"
    return rep


@emu_app.command("run")
def run(image: Path = typer.Argument(..., help="firmware image or ZIP"), ticks: int = TICKS, eeprom: Optional[Path] = EEPROM, eeprom_blank: bool = BLANK,
        ddc: Optional[list[str]] = DDC,
        row: str = ROW, no_ui: bool = NO_UI, timeout: float = TIMEOUT, report: bool = REPORT,
        fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Boot IMAGE in the emulator, run it for --ticks, and report boot milestones, UI state sequence, DDC replies and the state hash.

    Access: reads files; runs the emulator on temporary copies. Changes no input file.
    """
    st = _settings(ticks, eeprom, eeprom_blank, ddc, row, no_ui, timeout)
    with handled(as_json or fmt == "json"):
        obs = emurun.observe(emurun.locate(), image, st)
    emit(build_run(obs, st), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@emu_app.command("scenario")
def scenario(image: Path = typer.Argument(..., help="firmware image or ZIP"), row: str = typer.Argument(..., help="name of the scenario row"),
             ticks: Optional[int] = typer.Option(None, "--ticks", min=1, help="virtual ticks (default: the emu default for the row)"),
             eeprom: Optional[Path] = EEPROM, eeprom_blank: bool = BLANK, timeout: float = TIMEOUT,
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Run one HDMI/input scenario ROW (see `emu scenario list`) on IMAGE via `emu scenario run --json`.

    Access: reads files; runs the emulator on temporary copies. Changes no input file.
    """
    st = _settings(3, eeprom, eeprom_blank, None, row, False, timeout, ticks)
    with handled(as_json or fmt == "json"):
        emurun.check_image(image)
        sc = emurun.scenario(emurun.locate(), image, row, st)
    rep = Report("emu scenario", f"row {row}: ended {sc['ended']}, {len(sc['ui'])} UI state change(s)", subject=str(image))
    rep.notes += [BANNER, f"digest {sc['digest']}", f"icount {sc['icount']}"]
    _scenario(rep, sc)
    used = sc["registers_used"]
    rep.section("Registers used").tables.append(Table(["kind", "count"], [[k, used[k]] for k in sorted(used)]))
    rep.data = sc
    rep.result = "strict clean" if sc["strict_clean"] else "not strict clean"
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@emu_app.command("compare-patch")
def compare_patch(image: Path = typer.Argument(..., help="the original image"), patched: Path = typer.Argument(..., help="the patched image"), ticks: int = TICKS,
                  eeprom: Optional[Path] = EEPROM, eeprom_blank: bool = BLANK,
                  ddc: Optional[list[str]] = DDC, row: str = ROW, no_ui: bool = NO_UI, timeout: float = TIMEOUT,
                  fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Boot IMAGE and PATCHED with identical settings; report differences in boot, UI sequence, registers, DDC replies and state hash.

    Access: reads files; runs the emulator on temporary copies. Changes no input file.
    """
    st = _settings(ticks, eeprom, eeprom_blank, ddc, row, no_ui, timeout)
    with handled(as_json or fmt == "json"):
        binary = emurun.locate()
        a, b = emurun.observe(binary, image, st), emurun.observe(binary, patched, st)
    emit(build_compare(a, b, emurun.diff_observations(a, b)), fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.add_typer(emu_app, name="emu")

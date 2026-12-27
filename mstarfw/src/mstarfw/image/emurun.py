"""Run a firmware image in the Rust emulator by shelling out to the `emu` binary. Offline: no linking, no network.

The emulator is a pure function of the image bytes (16 MiB in, state out); it never touches a device. This module only
builds argument lists, runs the binary with a timeout and parses its `--json` / text output. It never builds the emulator
and never writes the image. The binary is located by `core.envcheck.find_emu` (EMU_BIN, else the newest
emulator-rs/target*/release/emu), the same function `mstarfw doctor` uses.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from mstarfw.core import envcheck
from mstarfw.core.errors import MstarfwError

FLASH_SIZE = 0x1000000
DEFAULT_TIMEOUT = 600.0
DEFAULT_ROW = "hdmi_1080p60_rgb"
BOOT_RE = re.compile(r"^(\w+)\s+entry at icount\s+(\d+)\s+pc (0x[0-9a-fA-F]+)\s*$")
HINT = "build it with `cd emulator-rs && cargo build --release` (this tool never builds it), or set EMU_BIN to an existing binary"


class EmuError(MstarfwError):
    """The emulator binary is missing, failed, timed out or printed something unparseable."""


@dataclass
class Settings:
    """Everything that must be identical for two boots to be comparable."""
    ticks: int = 3
    eeprom: Path | None = None
    eeprom_blank: bool = False
    ddc: list[str] = field(default_factory=list)  # raw DDC/CI payloads in hex (emulated only)
    row: str | None = DEFAULT_ROW  # scenario row used for the UI state sequence; None skips it
    scenario_ticks: int | None = None
    timeout: float = DEFAULT_TIMEOUT

    def common(self) -> list[str]:
        out: list[str] = []
        if self.eeprom is not None:
            out += ["--eeprom", str(self.eeprom)]
        if self.eeprom_blank:
            out.append("--eeprom-blank")
        return out


def locate(repo: Path | None = None, env: Mapping[str, str] | None = None) -> Path:
    """The emu binary, or EmuError with a hint (exit 3). Never builds anything."""
    env = os.environ if env is None else env
    p, how = envcheck.find_emu(repo if repo is not None else envcheck.find_repo(), env)
    if p is None:
        raise EmuError(f"emu binary {how}; {HINT}")
    if not os.access(p, os.X_OK):
        raise EmuError(f"emu binary {p} is not executable; {HINT}")
    return p


def check_image(path: Path) -> None:
    if not path.is_file():
        raise EmuError(f"{path}: not a file")
    n = path.stat().st_size
    if n != FLASH_SIZE:
        raise EmuError(f"{path}: {n} bytes; the emulator takes a 16 MiB ({FLASH_SIZE}) flash image")


def _tail(text: str, n: int = 400) -> str:
    text = text.strip()
    return text if len(text) <= n else "..." + text[-n:]


def run_emu(binary: Path, args: list[str], timeout: float, ok_codes: tuple[int, ...] = (0,)) -> str:
    """Run `emu args`; stdout on success. Timeouts, a missing binary and bad exit codes become EmuError."""
    try:
        r = subprocess.run([str(binary), *args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, check=False)
    except subprocess.TimeoutExpired:
        raise EmuError(f"emu {args[0]} timed out after {timeout:g} s (raise it with --timeout)") from None
    except OSError as e:
        raise EmuError(f"cannot run {binary}: {e}") from None
    if r.returncode not in ok_codes:
        raise EmuError(f"emu {' '.join(args[:2])} exited {r.returncode}: {_tail(r.stderr or r.stdout)}")
    return r.stdout


def _json(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as e:
        raise EmuError(f"emu {what}: output is not JSON ({e}); is the emu binary too old? {_tail(text, 120)!r}") from None


def parse_boot(text: str) -> list[dict[str, Any]]:
    """Milestones of `emu boot`: [{phase, icount, pc}]."""
    return [{"phase": m[1], "icount": int(m[2]), "pc": m[3]} for m in map(BOOT_RE.match, text.splitlines()) if m]


STATE_KEYS = ("phase", "pc", "icount", "interrupts", "dram_sha256", "sram_sha256")


def state_hash(rec: dict[str, Any]) -> str:
    """Compact comparable form of the state record: the two memory digests with the icount (the full record has far more)."""
    return f"dram {rec['dram_sha256'][:16]} sram {rec['sram_sha256'][:16]} icount {rec['icount']}"


def parse_ddc(text: str) -> list[dict[str, Any]]:
    """`emu ddc --json` lines (after the `ddc:start` record) as [{tag, sent, reply, ended, hung_at, dram_sha256}]."""
    out = []
    for line in text.splitlines():
        if not line.strip():
            continue
        rec = _json(line, "ddc")
        if rec.get("tag") == "ddc:start":
            continue
        out.append({k: rec.get(k) for k in ("tag", "sent", "reply", "ended", "hung_at", "dram_sha256")})
    return out


def parse_scenario(doc: dict[str, Any]) -> dict[str, Any]:
    """The part of `emu scenario run --json` worth comparing: UI states, strictness, and the registers the firmware used."""
    served = doc.get("served", {}).get("registers", [])
    regs = {r["register"]: {"reads": r.get("reads", 0), "writes": r.get("writes", 0), "bytes": r.get("bytes", 0)} for r in served}
    return {"row": (doc.get("rows") or [None])[0], "ended": doc.get("ended"), "ticks_run": doc.get("ticks_run"), "icount": doc.get("icount"),
            "ui": [[u["tick"], u["state"]] for u in doc.get("ui", [])], "strict_clean": doc.get("strict_clean"), "stop": doc.get("stop"),
            "unlisted": doc.get("unlisted", []), "registers_used": doc.get("registers_used", {}), "digest": doc.get("digest"), "registers": regs}


def scenario(binary: Path, image: Path, row: str, st: Settings) -> dict[str, Any]:
    args = ["scenario", "run", "--flash", str(image), "--json", *st.common()]
    if st.scenario_ticks:
        args += ["--ticks", str(st.scenario_ticks)]
    # exit 1 means a strict stop (still a valid JSON record); other codes are failures
    return parse_scenario(_json(run_emu(binary, [*args, row], st.timeout, (0, 1)), "scenario run"))


def observe(binary: Path, image: Path, st: Settings, want_boot: bool = True) -> dict[str, Any]:
    """Boot and run `image` under `st`; everything the report needs, as plain JSON-serialisable data."""
    check_image(image)
    obs: dict[str, Any] = {"image": str(image)}
    if want_boot:
        obs["boot"] = parse_boot(run_emu(binary, ["boot", str(image), *st.common()], st.timeout))
    rec = _json(run_emu(binary, ["run", str(image), "--ticks", str(st.ticks), "--json", *st.common()], st.timeout), "run")
    obs["state"] = {k: rec.get(k) for k in STATE_KEYS}
    obs["state_hash"] = state_hash(rec)
    if st.ddc:
        args = ["ddc", str(image), "--json", *st.common()]
        for m in st.ddc:
            args += ["--msg", m]
        obs["ddc"] = parse_ddc(run_emu(binary, args, st.timeout))
    if st.row:
        obs["scenario"] = scenario(binary, image, st.row, st)
    return obs


def diff_observations(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Differences between two observations of the same settings; empty lists mean equal."""
    d: dict[str, Any] = {"boot": [], "state": [], "ddc": [], "ui": None, "registers": []}
    for x, y in zip(a.get("boot", []), b.get("boot", [])):
        if x != y:
            d["boot"].append([x["phase"], f"icount {x['icount']} pc {x['pc']}", f"icount {y['icount']} pc {y['pc']}"])
    if len(a.get("boot", [])) != len(b.get("boot", [])):
        d["boot"].append(["milestones", str(len(a.get("boot", []))), str(len(b.get("boot", [])))])
    d["state"] = [[k, a["state"][k], b["state"][k]] for k in STATE_KEYS if a["state"][k] != b["state"][k]]
    for i, (x, y) in enumerate(zip(a.get("ddc", []), b.get("ddc", []))):
        if (x["reply"], x["ended"], x["hung_at"]) != (y["reply"], y["ended"], y["hung_at"]):
            d["ddc"].append([x["sent"], f"{x['ended']} {x['reply']}", f"{y['ended']} {y['reply']}"])
    sa, sb = a.get("scenario"), b.get("scenario")
    if sa and sb:
        if sa["ui"] != sb["ui"]:
            d["ui"] = [sa["ui"], sb["ui"]]
        for name in sorted(set(sa["registers"]) | set(sb["registers"])):
            ra, rb = sa["registers"].get(name), sb["registers"].get(name)
            if ra != rb:
                d["registers"].append([name, _rw(ra), _rw(rb)])
    return d


def _rw(r: dict[str, Any] | None) -> str:
    return "absent" if r is None else f"r{r['reads']} w{r['writes']}"


def has_diff(d: dict[str, Any]) -> bool:
    return any(d[k] for k in ("boot", "state", "ddc", "ui", "registers"))

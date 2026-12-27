"""Prepare the inputs of a Ghidra export from a firmware image: application binary, memory map, names, launcher.

Static and offline: reads the image, writes NEW files only. It exports the application only: the partitions, the boot prefix and
the standby area are recorded as offset and length. The closed areas of the application (`image.leftout`, the same ones as in `mstarfw code`) are zeros in the binary; the
memory map lists them, and the apply script puts a label and a comment on each. It does not start Ghidra (see `run_headless`, which the command calls only on explicit request) and never writes
into a Ghidra installation.
"""

from __future__ import annotations

import csv
import json
import os
import re
import subprocess
from pathlib import Path

from mstarfw.core import containers
from mstarfw.core.errors import FormatError, MstarfwError, RefusedError
from mstarfw.image import leftout
from mstarfw.image.codescan import header_base
from mstarfw.image.ghidra_templates import APPLY_SCRIPT, launcher
from mstarfw.image.model import FirmwareImage

LANGUAGE = "aeon:LE:32:default"  # ghidra-aeon fork language id (ldefs of the fork, not changed when mnemonics were renamed) [C]
# Alternative: the vendor Ghidra plugin registers "AEON:LE:32:R2" [C]. It has no named SPR table and prints vendor
# mnemonics; the fork stays the default because the plan and the application listings were built on it.
LABEL_TO_RUN = containers.PREFIX_LENGTH  # index labels = run-time - 0x3800 [C]
DELL_APP_SIZE = 2518752
DELL_CODE_END_OFFSET = 0xE4FC0  # code ends at run-time 0x2e87c0; tables and strings follow [C, Dell only]
RAM_END, RIU_BASE, RIU_SIZE = 0x600000, 0xA0000000, 0x800000
IMAGE_NAME, PLAN_NAME, SCRIPT_NAME, MAP_NAME, LAUNCH_NAME = "aeon_main_app.bin", "ghidra_plan.json", "GhidraApply.java", "memory_map.json", "run_ghidra_headless.sh"
PROJECT = "Export"
APPLIED_NAME = "ghidra_applied.txt"  # written by the script when it reached its end


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


def load_index(path: Path, code_end: int | None, size: int, base: int) -> tuple[list[dict], list[dict]]:
    """Rows of an index TSV (address, size, name, subsystem, confidence, evidence, detail) -> (functions, skipped).

    Addresses are labels (run-time minus 0x3800)."""
    try:
        rows = list(csv.DictReader(Path(path).read_text(encoding="utf-8").splitlines(), delimiter="\t"))
    except (OSError, UnicodeDecodeError) as e:
        raise FormatError(f"cannot read index {path}: {e}") from e
    if not rows or not {"address", "name"} <= set(rows[0]):
        raise FormatError(f"{path} is not an index TSV (needs address and name columns)")
    top = base + (code_end if code_end is not None else size)
    funcs, skipped, seen = [], [], set()
    for r in rows:
        try:
            label = int(r["address"], 16)
        except ValueError:
            skipped.append({"address": r["address"], "why": "unparsable address"})
            continue
        run = label + LABEL_TO_RUN
        if not base <= run < top:
            skipped.append({"address": r["address"], "why": f"run-time {run:#x} outside code"})
            continue
        if run in seen:
            skipped.append({"address": r["address"], "why": "duplicate address"})
            continue
        seen.add(run)
        sub = r.get("subsystem", "")
        funcs.append({"label": label, "run": run, "size": int(r["size"]) if r.get("size", "").isdigit() else None, "name": _safe(r["name"]),
                      "namespace": _safe(sub) if sub and sub != "unknown" else None,
                      "comment": f"[{r.get('confidence', '')}/{r.get('evidence', '')}] {r.get('detail', '')}".strip()})
    return funcs, skipped


def _part_why(ident: int, closed: dict[int, tuple[str, str]]) -> dict:
    if ident not in closed:
        return {"why": "end marker" if ident == leftout.END_MARKER else "not an input of the exporter"}
    what, grade = closed[ident]
    return {"why": f"left out by mstarfw: {grade} ({what})", "grade": grade}


def memory_map(img: FirmwareImage, code_end: int | None, areas: list[leftout.Area]) -> dict:
    app, base = img.app.content, header_base(img)
    blocks = [{"name": "code", "start": base, "end": base + (code_end if code_end is not None else len(app)), "executable": True}]
    if code_end is not None:
        blocks.append({"name": "data_tail", "start": base + code_end, "end": base + len(app), "executable": False})
    blocks.append({"name": "ram", "start": base + len(app), "end": RAM_END, "initialised": False})
    blocks.append({"name": "riu", "start": RIU_BASE, "end": RIU_BASE + RIU_SIZE, "initialised": False, "volatile": True})
    layout, closed = img.layout_of(), leftout.partitions(img)
    parts = [{"id": f"{p.ident:04x}", "flash_offset": layout[p.ident][0], "length": layout[p.ident][1], "opaque": p.opaque, "exported": False,
              **_part_why(p.ident, closed)} for p in img.parts]
    return {"kind": "mstarfw.ghidra_memory_map", "version": 1, "language": LANGUAGE, "image_file": IMAGE_NAME, "image_base": base,
            "label_to_run": LABEL_TO_RUN, "application": {"flash_offset": img.app_start, "size": len(app), "code_end_offset": code_end},
            "blocks": blocks, "left_out": [{**a.as_dict(base), "comment": a.sentence(), "content_here": "zeros"} for a in areas], "boot_prefix": {"flash_offset": img.prefix, "length": containers.PREFIX_LENGTH, "exported": False,
                                              "why": "boot and PM area; the PM bank holds an HDCP key blob and is never exported here"},
            "partitions": parts}


def prepare(img: FirmwareImage, out_dir: Path, index: Path | None = None, code_end: int | None = None, aliases=None) -> dict:
    """Write the exporter inputs below `out_dir` (new files only) and return a summary dict."""
    if code_end is None and len(img.app.content) == DELL_APP_SIZE:
        code_end = DELL_CODE_END_OFFSET
    app, base = img.app.content, header_base(img)
    if code_end is not None and not 0 < code_end <= len(app):
        raise MstarfwError(f"--code-end-offset {code_end:#x} is outside the {len(app):#x}-byte application")
    areas = leftout.of_image(img)
    has_plan = bool(index or areas)  # the apply script also marks the left-out areas
    names = [IMAGE_NAME, MAP_NAME, SCRIPT_NAME, LAUNCH_NAME] + ([PLAN_NAME] if has_plan else [])
    for n in names:
        if (out_dir / n).exists():
            raise RefusedError(f"{out_dir / n} exists; never overwritten")
    funcs, skipped = load_index(index, code_end, len(app), base) if index else ([], [])
    held = [f for f in funcs if leftout.at(areas, leftout.APPLICATION, f["run"] - base)]
    funcs = [f for f in funcs if f not in held]
    if aliases is not None:  # `alias` and `alias_pointer` per function (image.aliases.Aliases); the primary name is untouched
        for f in funcs:
            f["alias"], f["alias_pointer"] = aliases.text(f["name"]), aliases.pointer(f["name"])
    mm = memory_map(img, code_end, areas)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / IMAGE_NAME).write_bytes(leftout.blank(app, areas))
    (out_dir / MAP_NAME).write_text(json.dumps(mm, indent=2) + "\n")
    (out_dir / SCRIPT_NAME).write_text(APPLY_SCRIPT)
    if has_plan:
        plan = {"image_base": base, "code_end": base + code_end if code_end is not None else None,
                "uninitialised_blocks": [{"name": "ram", "start": base + len(app), "size": RAM_END - base - len(app)},
                                         {"name": "riu", "start": RIU_BASE, "size": RIU_SIZE, "volatile": True}], "functions": funcs,
                "left_out": [{"start": base + a.start, "size": a.size, "label": f"left_out_{base + a.start:08x}", "comment": a.sentence()} for a in areas]}
        (out_dir / PLAN_NAME).write_text(json.dumps(plan, indent=1) + "\n")
    sh = out_dir / LAUNCH_NAME
    sh.write_text(launcher(image_name=IMAGE_NAME, language=LANGUAGE, base=base, plan_name=PLAN_NAME, script_name=SCRIPT_NAME, has_plan=has_plan, project_name=PROJECT))
    sh.chmod(0o755)
    return {"files": names, "functions": len(funcs), "functions_left_out": len(held), "skipped": skipped, "left_out": areas, "code_end_offset": code_end, "application_size": len(app), "load_address": base}


def headless_command(ghidra_home: Path, out_dir: Path) -> list[str]:
    exe = Path(ghidra_home) / "support" / "analyzeHeadless"
    if not exe.is_file():
        raise MstarfwError(f"{exe} not found: --ghidra-home must be a Ghidra install (only analyzeHeadless is ever used, never the GUI)")
    return ["/bin/sh", str(out_dir / LAUNCH_NAME)]


def run_headless(ghidra_home: Path, out_dir: Path, timeout: int = 3600) -> int:
    """Run the generated launcher (analyzeHeadless). Reads the install; writes only into `out_dir/ghidra_project`."""
    cmd = headless_command(ghidra_home, out_dir)
    return subprocess.run(cmd, env={**os.environ, "GHIDRA_HOME": str(ghidra_home)}, check=False, timeout=timeout).returncode  # noqa: S603

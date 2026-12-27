"""The slot check: `binlint` on the manager, and on the code that goes into one of its two code copies.

    poetry run python firmware/loader/lint_module.py custom-menu firmware/menu/menu_live.bin

`fwtool copy` runs the same check and builds nothing without a pass. What the code is allowed to do is declared in
module_lint.json, each entry with its reason. binlint is built first (cargo, with the locked versions). Files only.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]

from firmware.loader import binlint  # noqa: E402
from firmware.loader.binlint import api, build_tool, patch  # noqa: E402
from fwtool import slot  # noqa: E402

DECLARATIONS = Path(__file__).with_name("module_lint.json")


class ModuleLintError(Exception):
    pass


def report(packed: bytes, name: str, hooks: list | None = None) -> dict:
    """binlint's report on the packed module `name`, or on slot code with the `hooks` its build lists. A name without an entry
    in module_lint.json declares nothing."""
    declared = {"lint": json.loads(DECLARATIONS.read_text()).get(name, {})}
    build_tool()
    with tempfile.TemporaryDirectory() as tmp:
        module, desc, out = (Path(tmp) / n for n in ("m.module", "desc.json", "report.json"))
        module.write_bytes(packed)
        desc.write_text(json.dumps(declared if hooks is None else {**declared, "hooks": hooks}))
        try:
            argv = binlint.arguments("--module" if hooks is None else "--slot", module, desc, out)
        except (patch.PatchError, api.WrongImageError) as e:
            raise ModuleLintError(f"{name}: {e}") from e
        done = subprocess.run(argv, capture_output=True, text=True, check=False)
        if done.returncode not in (0, 1, 2) or not out.is_file():
            raise ModuleLintError(f"{name}: binlint exit {done.returncode}: {done.stderr[-500:]}")
        return json.loads(out.read_text())


def check(name: str, packed: bytes, *, diagnostic: bool = False, hooks: list | None = None) -> bytes:
    """`packed`, if every rule passes. With `diagnostic` a failure is only reported: for a build that breaks a rule on
    purpose and is for the emulator."""
    rep = report(packed, name, hooks)
    bad = [f"{rule}: {r['findings'] or r['why_not_checked']}" for rule, r in rep["rules"].items() if r["status"] != "PASS"]
    if bad and not diagnostic:
        raise ModuleLintError(f"{name}: {rep['verdict']}: {'; '.join(bad)[:2000]}")
    if bad:
        print(f"{name}: does NOT pass the slot check, for the emulator only: {'; '.join(b[:200] for b in bad)}")
        return packed
    print(f"{name}: passes the slot check")
    for site in rep.get("accepted", []):  # passed on a reviewer's word, not on the bytes
        print(f"  accepted as declared, not followed: {site}")
    return packed


def slot_code(name: str, body: Path) -> dict:
    """binlint's report on the slot code of a build: `body` and the .json file next to it."""
    info = json.loads(body.with_suffix(".json").read_text())
    packed = slot.pack(body.read_bytes(), 0, slot.SLOTS[0], 1, entry=info["entry"], interface=info["interface"])
    return report(packed, name, info["hooks"])


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: lint_module.py NAME BODY.bin", file=sys.stderr)
        return 3
    try:
        rep = slot_code(argv[0], Path(argv[1]))
    except (ModuleLintError, OSError, subprocess.SubprocessError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 3
    for rule, r in rep["rules"].items():
        print(f"{rule:14} {r['status']}", *(r["findings"] or []), r["why_not_checked"] or "")
    for note in rep["notes"]:
        print(f"note: {note}")
    for site in rep.get("accepted", []):
        print(f"accepted as declared, not followed: {site}")
    return {"PASS": 0, "FAIL": 1}.get(rep["verdict"], 2)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

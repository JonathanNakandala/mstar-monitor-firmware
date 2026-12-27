#!/usr/bin/env python3
"""Write the "what is supported" tables into the docs. Opens no device.

  poetry run python scripts/gen_support_tables.py            write the tables
  poetry run python scripts/gen_support_tables.py --check    write nothing; exit 1 if a table is out of date

What can be counted in this repository (the instruction data) is counted every time. What needs firmware files or a built
emulator was measured once and is kept in support_tables.json. Repeat it with:

  poetry run python scripts/gen_support_tables.py --firmware FOLDER --work NEW_FOLDER     every file, a few minutes
  poetry run python scripts/gen_support_tables.py --emulator emulator-rs/target/release/emu --work NEW_FOLDER

Add --check to compare with the kept numbers and change nothing (exit 1 when they differ). Files are recognised by their
SHA-256, so any names will do; files you do not have are left as they are. Only counts and yes or no are kept.
"""

import argparse
import collections
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import docblocks

REPO = Path(__file__).resolve().parents[1]
COMMAND = "poetry run python scripts/gen_support_tables.py"
DATA = REPO / "scripts" / "support_tables.json"
GROUPS = {"core": "Core", "vector": "Vector", "mac": "Multiply and accumulate", "dsp": "Signal processing", "fpu": "Floating point",
          "lwq": "Quad-word load"}
SECOND_SET = "keeps its own menu text in the application"  # `strings list`, where the only text part is a small second set
QUICK = ("check", "text", "tables", "edid", "fald", "ddc")


# --- instructions: counted from the data in this repository

def instructions(root: Path, kept: dict) -> dict:
    forms = json.loads((root / "compiler/isa/isa_facts.json").read_text(encoding="utf-8"))["forms"]
    tiers = {f["mnemonic"]: f for f in json.loads(
        (root / "emulator-rs/data/isa/aeon_r2_confidence.json").read_text(encoding="utf-8"))["forms"] if f["source"] != "v1_placeholder"}
    lines = [ln.split("\t") for ln in (root / "compiler/isa/stock_census.tsv").read_text(encoding="utf-8").splitlines()]
    head, census = lines[0], {ln[0]: [int(x) for x in ln[1:]] for ln in lines[1:]}
    dell = head.index("dell_M2T102") - 1
    group = {f["mnemonic"]: f["group"] for f in (forms.values() if isinstance(forms, dict) else forms)}
    if set(group) != set(tiers) or not set(census) <= set(group):
        raise SystemExit("error: the instruction files do not list the same instructions")
    if unknown := (set(kept["run"]) | set(kept["run_with_option"])) - set(group):
        raise SystemExit(f"error: support_tables.json names unknown instructions: {' '.join(sorted(unknown))}")
    used = {m: c for m, c in census.items() if any(c)}
    count: dict[str, collections.Counter] = {g: collections.Counter() for g in GROUPS}
    for m, g in group.items():
        c = count[g]
        c["known"] += 1
        c["used"] += m in used
        c["dell"] += m in used and used[m][dell] > 0
        c["run"] += m in kept["run"]
        c["option"] += m in kept["run_with_option"]
        c["seen_run"] += tiers[m]["evidence"]["executed_encodings"] > 0
        c["banned"] += tiers[m]["ban"] is not None
    return {"count": count, "total": sum(count.values(), collections.Counter()), "programs": len(head) - 1, "used": used, "dell": dell}


def instruction_blocks(d: dict) -> dict[str, str]:
    cols = ("known", "used", "dell", "seen_run", "run", "banned")
    rows = [[GROUPS[g], *(str(c[k]) for k in cols)] for g, c in d["count"].items()]
    rows.append(["**All**", *(f"**{d['total'][k]}**" for k in cols)])
    summary = docblocks.table(["Group", "Known", f"In {d['programs']} application programs", "In the Dell's program", "Run by the Dell's program in the emulator",
                               "The emulator can run", "Kept out of the compiler"], rows)
    listed = sorted(d["used"].items(), key=lambda kv: (-kv[1][d["dell"]], kv[0]))
    used = docblocks.table(["Instruction", "Times in the Dell's program", "Programs that have it"],
                           [[f"`{m}`", f"{c[d['dell']]:,}", f"{sum(x > 0 for x in c)} of {d['programs']}"] for m, c in listed])
    return {"instruction-groups": summary, "instructions-used": used}


def measure_emulator(emu: Path, work: Path) -> list[str]:
    """Build one word per instruction from the decoder's pattern, run it, and list those the emulator has a meaning for."""
    pattern: dict[str, str] = {}
    for f in sorted((REPO / "emulator-rs/crates/emu-aeon-decode/src/tables").glob("*.rs")):
        pattern.update(re.findall(r'\("([a-z]+\.[A-Za-z0-9_.]+)",\s*"([^"]+)"', f.read_text(encoding="utf-8")))
    fixed = {m: (int("".join("1" if c in "01" else "0" for c in p), 2), int("".join(c if c in "01" else "0" for c in p), 2), len(p))
             for m, p in pattern.items()}
    run = []
    for m, p in sorted(pattern.items()):
        for fill in ("0", "00001", "00010", "1", "0101"):
            bits = "".join(c if c in "01" else (fill * len(p))[i] for i, c in enumerate(p))
            word = int(bits, 2)
            if any(o != m and n == len(p) and word & mask == value and mask.bit_count() >= fixed[m][0].bit_count()
                   for o, (mask, value, n) in fixed.items()):
                continue  # these bits are another instruction
            path = work / "word.raw"
            path.write_bytes(word.to_bytes(len(p) // 8, "big"))
            r = subprocess.run([emu, "bare", path, "--format", "raw", "--max-insns", "1", "--json"], capture_output=True, text=True)
            if "unknown instruction" not in (json.loads(r.stdout)["end"]["detail"] or ""):
                run.append(m)
                break
    return run


# --- the firmware tool on one file per monitor: measured

def mstarfw(args: list[str]) -> tuple[int, str, str]:
    env = dict(os.environ, PYTHONPATH=str(REPO / "mstarfw" / "src"))
    r = subprocess.run([sys.executable, "-B", "-m", "mstarfw", *args], capture_output=True, text=True, timeout=900, env=env)
    return r.returncode, r.stdout, r.stderr


def find(folder: Path, wanted: dict[str, int]) -> dict[str, Path]:
    """{sha256: path} of the wanted files (sha256: size) below a folder."""
    found: dict[str, Path] = {}
    sizes = set(wanted.values())
    for p in sorted(folder.rglob("*")):
        if p.is_file() and p.stat().st_size in sizes:
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            if digest in wanted:
                found.setdefault(digest, p)
    return found


def measure_file(path: Path, work: Path | None, only: tuple[str, ...] | None = None) -> dict:
    f = str(path)

    def yes(args: list[str]) -> bool:
        return mstarfw(args)[0] == 0

    def tables() -> list[int]:
        m = re.search(r"(\d+) tables found, (\d+) not found", mstarfw(["tables", "list", f])[1])
        return [int(m[1]), int(m[1]) + int(m[2])] if m else [0, 0]

    def edid() -> int:
        m = re.search(r"(\d+) EDID header matches, (\d+) with a bad", mstarfw(["edid", "list", f])[1])
        return int(m[1]) - int(m[2]) if m else 0

    def text() -> str:
        code, _, said = mstarfw(["strings", "list", f])
        if code == 0 and SECOND_SET not in said:
            return "own part"
        m = re.search(r"coded OSD text tables: \d+ \((\d+) strings", mstarfw(["app-strings", "list", f])[1])
        return f"in the program, {m[1]} texts" if m and m[1] != "0" else "not found"

    def pictures() -> int:
        out = work / f"{path.stem}-extract"
        mstarfw(["extract", f, "--out", str(out)])
        return sum(1 for _ in out.rglob("*.png"))

    todo = {"check": lambda: ("ok", "warnings", "fails", "unreadable")[mstarfw(["check", f])[0]], "rebuild": lambda: yes(["verify", f]),
            "text": text, "render": lambda: yes(["osd", "render", f, "--limit", "6", "--lang", "1", "--out-dir", str(work / f"{path.stem}-osd")]),
            "pictures": pictures, "tables": tables, "edid": edid, "fald": lambda: yes(["fald", "info", f]), "ddc": lambda: yes(["ddc", "list", f])}
    return {k: v() for k, v in todo.items() if only is None or k in only}


def tool_block(files: list[dict]) -> dict[str, str]:
    def yn(v: bool) -> str:
        return "Yes" if v else "No"
    rows = [[x["name"], x["result"]["check"], "Same file" if x["result"]["rebuild"] else "**Differs**", x["result"]["text"], yn(x["result"]["render"]),
             str(x["result"]["pictures"]), "{} of {}".format(*x["result"]["tables"]), str(x["result"]["edid"]), yn(x["result"]["fald"]),
             yn(x["result"]["ddc"])] for x in files]
    return {"firmware-tool": docblocks.table(["Firmware", "`check`", "Unpack and rebuild", "Menu text", "`osd render`", "Pictures", "`tables`", "`edid`",
                                              "`fald info`", "`ddc list`"], rows)}


# --- pages

def pages(root: Path, data: dict) -> dict[Path, str]:
    blocks = {**instruction_blocks(instructions(root, data["instructions"])), **tool_block(data["firmware"])}
    where = {"docs/chip/instructions.md": ("instruction-groups", "instructions-used"), "docs/support.md": ("firmware-tool",)}
    wanted = {}
    for page, names in where.items():
        text = (root / page).read_text(encoding="utf-8")
        for n in names:
            text = docblocks.replace(text, n, blocks[n])
        wanted[root / page] = text
    return wanted


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if something is out of date")
    ap.add_argument("--firmware", type=Path, help="measure the firmware tool again on the files found below this folder")
    ap.add_argument("--emulator", type=Path, help="measure again which instructions this emulator program runs")
    ap.add_argument("--work", type=Path, help="new folder for what the measurements write; it is not removed")
    ap.add_argument("--quick", action="store_true", help="with --firmware: only the commands that write no files")
    ap.add_argument("--root", type=Path, default=REPO, help=argparse.SUPPRESS)
    ap.add_argument("--data", type=Path, default=DATA, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    data = json.loads(args.data.read_text(encoding="utf-8"))
    differ = []
    if (args.emulator or (args.firmware and not args.quick)) and not args.work:
        ap.error("--work NEW_FOLDER is needed for this")
    if args.work:
        args.work.mkdir(parents=True)
    if args.firmware:
        found = find(args.firmware, {x["sha256"]: x["size"] for x in data["firmware"]})
        for x in data["firmware"]:
            if x["sha256"] not in found:
                print(f"not measured, no such file: {x['name']}")
                continue
            new = measure_file(found[x["sha256"]], args.work, QUICK if args.quick else None)
            old = {k: x["result"].get(k) for k in new}
            print(f"{x['name']}: {'as kept' if new == old else 'DIFFERS'}")
            if new != old:
                differ.append(f"{x['name']}: kept {old}, now {new}")
                x["result"] = {**x["result"], **new}
    if args.emulator:
        run = measure_emulator(args.emulator.resolve(), args.work)
        if run != data["instructions"]["run"]:
            differ.append(f"the emulator runs {len(run)} instructions, kept {len(data['instructions']['run'])}")
            data["instructions"]["run"] = run
    if args.check:
        print("\n".join(differ), end="\n" if differ else "")
        return docblocks.finish(pages(args.root, data), True, args.root, COMMAND) or (1 if differ else 0)
    if differ:
        args.data.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    return docblocks.finish(pages(args.root, data), False, args.root, COMMAND)


if __name__ == "__main__":
    sys.exit(main())

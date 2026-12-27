#!/usr/bin/env python3
"""Write the tables of docs/chip/instruction-reference.md. Needs no firmware and opens no device.

  poetry run python scripts/gen_instruction_reference.py           write the tables
  poetry run python scripts/gen_instruction_reference.py --check   write nothing; exit 1 if the page is out of date

The meanings are in scripts/instruction_meanings.toml. Names, operands, lengths, limits, evidence and counts come from
the project's instruction data. The data also decides what counts as understood (see `classify`).
"""

import argparse
import html
import json
import sys
import tomllib
from pathlib import Path

import docblocks

REPO = Path(__file__).resolve().parents[1]
COMMAND = "poetry run python scripts/gen_instruction_reference.py"
PAGE = "docs/chip/instruction-reference.md"
MEANINGS = "scripts/instruction_meanings.toml"
GROUPS = {"constants": "constants", "arithmetic": "arithmetic", "logic": "logic", "muldiv": "muldiv", "compare": "compare",
          "branches": "branches", "memory": "memory", "special": "special", "other": "other"}
LARGE = {"vector": "Vector", "mac": "Multiply and accumulate", "dsp": "Signal processing", "fpu": "Floating point",
         "lwq": "Quad-word load", "core": "Core"}
TABLES = ("disagree", "switch", "model", "nothing", "guess")


class DataError(SystemExit):
    def __init__(self, text: str):
        super().__init__(f"error: {text}")


def load(root: Path) -> dict:
    def read(name: str) -> str:
        return (root / name).read_text(encoding="utf-8")

    forms = {f["mnemonic"]: f for f in json.loads(read("compiler/isa/isa_facts.json"))["forms"]}
    conf = {f["mnemonic"]: f for f in json.loads(read("emulator-rs/data/isa/aeon_r2_confidence.json"))["forms"]
            if f["source"] != "v1_placeholder"}
    run = json.loads(read("scripts/support_tables.json"))["instructions"]
    census = [ln.split("\t") for ln in read("compiler/isa/stock_census.tsv").splitlines()]
    dell = census[0].index("dell_M2T102")
    return {"forms": forms, "conf": conf, "run": set(run["run"]), "option": set(run["run_with_option"]),
            "dell": {ln[0]: int(ln[dell]) for ln in census[1:]}, "meanings": tomllib.loads(read(MEANINGS))}


def classify(d: dict, name: str) -> str:
    """`understood`, or the name of the table of the meanings file that must hold the instruction.

    Understood: the emulator runs it without a switch, does something for it (or it is a no-operation by design), two
    sources do not disagree, and it was run by the Dell's program or compared with the vendor's simulator.
    """
    m, ev = d["meanings"], d["conf"][name]["evidence"]
    if name in m["disagree"]:
        return "disagree"
    if name in d["option"]:
        return "switch"
    if name not in d["run"]:
        return "core" if d["forms"][name]["group"] == "core" else "large"
    if name in m["nothing"]:
        return "nothing"
    return "understood" if ev["executed_encodings"] or ev["simulator_agree"] else "model"


def check_data(d: dict) -> dict[str, str]:
    """Every instruction has exactly one entry, and it is the entry the data calls for. Returns {name: class}."""
    m = d["meanings"]
    have: dict[str, str] = {}

    def put(name: str, kind: str) -> None:
        if name not in d["forms"]:
            raise DataError(f"{MEANINGS}: no instruction is called {name}")
        if name in have:
            raise DataError(f"{MEANINGS}: {name} has two entries")
        have[name] = kind

    for r in m["row"]:
        if r["group"] not in GROUPS:
            raise DataError(f"{MEANINGS}: unknown group {r['group']}")
        if set(r.get("other", {})) - set(r["forms"]):
            raise DataError(f"{MEANINGS}: a formula for a form that is not in its row: {r['forms']}")
        for name in r["forms"]:
            put(name, "understood")
    for table in TABLES:
        for name in m[table]:
            put(name, "core" if table == "guess" else table)
    for group, names in m["group_members"].items():
        for name in names:
            put(name, "large")
            if d["forms"][name]["group"] != group:
                raise DataError(f"{MEANINGS}: {name} is not in the group {group}")
    if missing := sorted(set(d["forms"]) - set(have)):
        raise DataError(f"{MEANINGS}: no entry for {' '.join(missing)}")
    if unknown := sorted((d["run"] | d["option"]) - set(d["forms"])):
        raise DataError(f"support_tables.json names unknown instructions: {' '.join(unknown)}")
    for name, kind in have.items():
        if (want := classify(d, name)) != kind:
            raise DataError(f"{MEANINGS}: {name} is listed as `{kind}`, but the data makes it `{want}`")
    return have


def operand_names(form: dict) -> list[tuple[str, dict]]:
    """[(name used on the page and in formulas, operand)] in printed order."""
    ops = form["operands"]
    constants = [i for i, o in enumerate(ops) if o["kind"] == "imm"]
    out = []
    for i, o in enumerate(ops):
        kind = o["kind"]
        if kind == "reg":
            name = "rD" if o["field"] == "?" else o["text"]
        elif kind == "imm":
            name = f"k{constants.index(i) + 1}" if len(constants) > 1 else "k"
        elif kind == "mem":
            name = "off(rA)"
        elif kind == "target":
            name = "target"
        else:
            name = o["text"]
        out.append((name, o))
    return out


def shown(form: dict) -> str:
    ops = ",".join(n for n, _ in operand_names(form))
    return f"{form['mnemonic']} {ops}".strip()


def limits(form: dict, op: dict) -> tuple[int, int, int]:
    """(lowest, highest, step) of a constant, offset or target distance, from the field of the encoding."""
    width, step = form["fields"][op["field"]]["width"], 1 << op["shift"]
    low, high = (-(1 << width - 1), (1 << width - 1) - 1) if op["signed"] else (0, (1 << width) - 1)
    return low * step, high * step, step


def limit_text(forms: list[dict]) -> str:
    """"`k`: -16 to 15 (bt), -128 to 127 (bn)" for each constant of the forms of one row."""
    found: dict[str, list[tuple[str, str]]] = {}
    for f in forms:
        for name, op in operand_names(f):
            if op["kind"] not in ("imm", "mem", "target"):
                continue
            low, high, step = limits(f, op)
            text = f"{low:,} to {high:,}" + (f" in steps of {step}" if step > 1 else "")
            label = {"mem": "`off`", "target": "distance in bytes"}.get(op["kind"], f"`{name}`")
            found.setdefault(label, []).append((f["mnemonic"].split(".")[0], text))
    parts = []
    for label, values in found.items():
        if len({t for _, t in values}) == 1:
            parts.append(f"{label}: {values[0][1]}")
        else:
            parts.append(f"{label}: " + ", ".join(f"{t} (`{p}`)" for p, t in values))
    return "; ".join(parts)


def unbroken(form: dict) -> str:
    """Name and operands on one line, so that the lines of the cells of a row stay level."""
    return f'<code style="white-space:pre">{shown(form)}</code>'


def code(text: str) -> str:
    """A code span that survives a table cell: a `|` would end the cell."""
    if "|" in text:
        return "<code>" + html.escape(text, quote=False).replace("|", "&#124;") + "</code>"
    return f"`{text}`"


def table(head: list[str], rows: list[list[str]]) -> str:
    """Like docblocks.table, but the cells are already safe."""
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(c or " " for c in r) + " |" for r in lines)


def used(d: dict, name: str) -> str:
    count = d["dell"].get(name, 0)
    return f"{count:,}" if count else "–"


def mark(d: dict, name: str) -> str:
    return "" if d["conf"][name]["evidence"]["simulator_agree"] else " †"


def formula_cell(row: dict) -> str:
    if not row["formula"]:
        return "(nothing)"

    def steps(text: str) -> str:
        return "<br>".join(code(s.strip()) for s in text.split(";"))

    main = steps(row["formula"])
    for name, text in row.get("other", {}).items():
        main += f"<br>`{name.split('.')[0]}` form:<br>{steps(text)}"
    return main


def understood_table(d: dict, group: str) -> str:
    rows = []
    for r in d["meanings"]["row"]:
        if r["group"] != group:
            continue
        forms = [d["forms"][n] for n in r["forms"]]
        limit = limit_text(forms)
        rows.append([
            "<br>".join(unbroken(f) + mark(d, f["mnemonic"]).replace(" ", "&#160;") for f in forms),
            "<br>".join(str(f["length"]) for f in forms),
            r["text"] + (f"<br>{limit}" if limit else ""),
            formula_cell(r),
            "<br>".join(used(d, f["mnemonic"]) for f in forms),
        ])
    return table(["Instruction", "Bytes", "What it does", "Formula", "Uses in the Dell"], rows)


def listed_table(d: dict, kind: str, head: list[str]) -> str:
    rows = []
    for name, entry in d["meanings"][kind].items():
        f = d["forms"][name]
        cells = [entry] if isinstance(entry, str) else list(entry)
        if kind in ("guess", "nothing"):
            cells = [cells[0] or "no guess"]
        rows.append([unbroken(f), str(f["length"]), *(c.replace("|", "&#124;") for c in cells), used(d, name)])
    return table(["Instruction", "Bytes", *head, "Uses in the Dell"], rows)


def signature(form: dict) -> str:
    short = {"reg": "r", "vreg": "v", "imm": "k", "target": "address", "mem": "k(r)", "acc": "accumulator", "queue": "queue"}
    return ",".join(short.get(o["kind"], o["kind"]) for o in form["operands"]) or "none"


def large_groups(d: dict) -> str:
    out = []
    for group, names in d["meanings"]["group_members"].items():
        out += [f"### {LARGE[group]} ({len(names)})", "",
                f"The names suggest (a guess): {d['meanings']['group_guess'][group]}.", ""]
        by: dict[tuple[int, str], list[str]] = {}
        for n in names:
            f = d["forms"][n]
            by.setdefault((f["length"], signature(f)), []).append(n)
        rows = [[str(length), f"`{sig}`" if sig != "none" else "none", ", ".join(f"`{n}`" for n in members)]
                for (length, sig), members in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
        out += [table(["Bytes", "Operands", "Instructions"], rows), ""]
    return "\n".join(out).rstrip()


def counts(d: dict, have: dict[str, str]) -> str:
    def n(*kinds: str) -> int:
        return sum(k in kinds for k in have.values())

    weak = sum(k == "understood" and not d["conf"][m]["evidence"]["simulator_agree"] for m, k in have.items())
    rows = [["[Understood](#understood)", str(n("understood"))],
            ["— of these only run by the firmware, never compared (†)", str(weak)],
            ["[The emulator acts on it, nothing checks it](#acted-on-but-not-checked)", str(n("model"))],
            ["[The emulator steps over it](#stepped-over)", str(n("nothing"))],
            ["[Two sources disagree](#sources-disagree)", str(n("disagree"))],
            ["[Only with a switch](#only-with-a-switch)", str(n("switch"))],
            ["[No meaning at all](#no-meaning-at-all), core", str(n("core"))],
            ["[No meaning at all](#no-meaning-at-all), further groups", str(n("large"))],
            ["**All**", f"**{len(have)}**"]]
    return table(["Section", "Instructions"], rows)


def page(root: Path) -> str:
    d = load(root)
    have = check_data(d)
    blocks = {"counts": counts(d, have)}
    blocks |= {f"understood-{g}": understood_table(d, g) for g in GROUPS}
    blocks["model"] = listed_table(d, "model", ["What the emulator does", "The name suggests (a guess)"])
    blocks["nothing"] = listed_table(d, "nothing", ["The name suggests (a guess)"])
    blocks["disagree"] = listed_table(d, "disagree", ["What it is meant to do", "Where they differ"])
    blocks["switch"] = listed_table(d, "switch", ["What the emulator does with the switch on", "The name suggests (a guess)"])
    blocks["guess"] = listed_table(d, "guess", ["The name suggests (a guess)"])
    blocks["groups"] = large_groups(d)
    text = (root / PAGE).read_text(encoding="utf-8")
    for name, body in blocks.items():
        text = docblocks.replace(text, name, body)
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if the page is out of date")
    ap.add_argument("--root", type=Path, default=REPO, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    return docblocks.finish({args.root / PAGE: page(args.root)}, args.check, args.root, COMMAND)


if __name__ == "__main__":
    sys.exit(main())

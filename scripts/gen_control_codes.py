#!/usr/bin/env python3
"""Write the monitor pages and the grid of all codes in docs/control-codes/ from the TOML files in its data/. Opens no device.

  poetry run python scripts/gen_control_codes.py           check the data and write the pages
  poetry run python scripts/gen_control_codes.py --check   write nothing; exit 1 if data is wrong or a page is out of date

How to add a monitor: docs/control-codes/adding-a-monitor.md
"""

import argparse
import re
import sys
import tomllib
from pathlib import Path

import control_grid
import docblocks

REPO = Path(__file__).resolve().parents[1]
COMMAND = "poetry run python scripts/gen_control_codes.py"

READ = {"monitor": "Yes, seen", "emulator": "Yes, emulator", "code": "Yes, code", "none": "No", "unknown": "?"}
SET = {"monitor": "Yes, seen", "emulator": "Yes, emulator", "code": "Yes, code", "no-effect": "Nothing happens", "none": "No",
       "unknown": "?"}
DANGER = {"none": "", "care": "Care", "do-not-send": "**Do not send**"}
EVIDENCE = {"monitor": "Seen", "emulator": "Emulator", "code": "Code"}

MONITOR_KEYS = {"name": str, "firmware": str, "page": str, "commands": str, "vcp": str, "read_sweep": bool, "intro": str,
                "notes": list, "sources": list}
MONITOR_OPTIONAL = {"intro", "page"}
CODE_KEYS = {"code": str, "name": str, "read": str, "set": str, "danger": str, "values": str, "effect": str, "meaning": dict}
CODE_NEEDED = {"code", "read", "set"}
DNS_KEYS = {"what": str, "why": str, "evidence": str}
HEX2 = re.compile(r"[0-9A-F]{2}")
# Three or more bytes in a row look like a message somebody could paste: 51 84 03, 0x51, 0x84, 0x03 or 518403C0.
READY_MESSAGE = re.compile(r"\b[0-9A-Fa-f]{2}(?: [0-9A-Fa-f]{2}\b){2,}|0x[0-9A-Fa-f]{2}(?:[ ,]+0x[0-9A-Fa-f]{2}\b){2,}"
                           r"|\b(?=[0-9A-Fa-f]*[0-9])[0-9A-Fa-f]{8,}\b")


class DataError(ValueError):
    pass


def advertised(vcp: str) -> dict[str, list[str]]:
    """{"14": ["01", "04"], "10": []} from the vcp(...) part of a capability string."""
    rest = re.sub(r"([0-9A-F]{2})(?:\(([0-9A-F ]*)\))?", "", vcp)
    if rest.strip():
        raise DataError(f"vcp: cannot read {rest.strip()!r}")
    return {m[1]: (m[2] or "").split() for m in re.finditer(r"([0-9A-F]{2})(?:\(([0-9A-F ]*)\))?", vcp)}


def _keys(where: str, got: dict, known: dict, needed: set) -> None:
    for k, v in got.items():
        if k not in known:
            raise DataError(f"{where}: unknown key {k!r}")
        if not isinstance(v, known[k]):
            raise DataError(f"{where}: {k} must be {known[k].__name__}")
    if missing := needed - set(got):
        raise DataError(f"{where}: missing {', '.join(sorted(missing))}")


def check(data: dict, names: dict) -> None:
    """Raise DataError when a monitor file does not follow the schema or contradicts itself."""
    _keys("file", data, {"monitor": dict, "code": list, "do_not_send": list}, {"monitor", "code"})
    mon = data["monitor"]
    _keys("monitor", mon, MONITOR_KEYS, set(MONITOR_KEYS) - MONITOR_OPTIONAL)
    if not mon["sources"]:
        raise DataError("monitor: sources is empty; say where the rows come from")
    adv = advertised(mon["vcp"])
    seen: list[str] = []
    for c in data["code"]:
        where = f"code {c.get('code', '?')}"
        _keys(where, c, CODE_KEYS, CODE_NEEDED)
        if not HEX2.fullmatch(c["code"]):
            raise DataError(f"{where}: write the code as two hexadecimal digits, capitals")
        if c["code"] not in names and "name" not in c:
            raise DataError(f"{where}: no usual name in _names.toml, so give a name (or \"Not known\")")
        for key, known in (("read", READ), ("set", SET), ("danger", DANGER)):
            if key in c and c[key] not in known:
                raise DataError(f"{where}: {key} must be one of {', '.join(known)}")
        if mon["read_sweep"] and c["read"] == "unknown":
            raise DataError(f"{where}: read_sweep says every code was asked, so read cannot be unknown")
        for v in c.get("meaning", {}):
            if not re.fullmatch(r"(?:[0-9A-F]{2}){1,2}", v):
                raise DataError(f"{where}: value {v!r} is not one or two bytes in hexadecimal")
        for text in (c.get("values", ""), c.get("effect", ""), *c.get("meaning", {}).values()):
            if READY_MESSAGE.search(text.replace("`", "")):
                raise DataError(f"{where}: no ready-made messages")
        seen.append(c["code"])
    if seen != sorted(set(seen)):
        raise DataError("codes must be in order, each one once")
    if missing := set(adv) - set(seen):
        raise DataError(f"advertised but without a row: {' '.join(sorted(missing))}")
    warned = " ".join(d.get("what", "") for d in data.get("do_not_send", []))
    for c in data["code"]:
        if c.get("danger") == "do-not-send" and f"`{c['code']}`" not in warned:
            raise DataError(f"code {c['code']}: marked do-not-send, so explain it in a do_not_send entry")
    for d in data.get("do_not_send", []):
        _keys("do_not_send", d, DNS_KEYS, set(DNS_KEYS))
        if d["evidence"] not in EVIDENCE:
            raise DataError(f"do_not_send: evidence must be one of {', '.join(EVIDENCE)}")
        if READY_MESSAGE.search(f"{d['what']}. {d['why']}".replace("`", "")):
            raise DataError("do_not_send: no ready-made messages")


def _row(c: dict, adv: dict, names: dict) -> list[str]:
    name = c.get("name") or names[c["code"]]["name"]
    values = c.get("values", "") or (f"[See below](#values-of-{c['code'].lower()})" if c.get("meaning") else "")
    usual = names.get(c["code"], {}).get("care", "")
    danger = DANGER[c.get("danger", "care" if usual else "none")]
    effect = ". ".join(x for x in (danger, c.get("effect", usual)) if x)
    return [f"`{c['code']}`", name, "Yes" if c["code"] in adv else "", READ[c["read"]], SET[c["set"]], values, effect]


def page(data: dict, names: dict, source: str) -> str:
    mon, codes = data["monitor"], data["code"]
    adv = advertised(mon["vcp"])
    head = ["Code", "Name", "Advertised", "Read", "Set", "Values", "Good to know"]
    model = f"[{mon['name']}]({mon['page']})" if "page" in mon else mon["name"]
    asked = [c for c in codes if c["read"] not in ("none", "unknown")]
    count = f"It advertises {len(adv)} codes"
    if mon["read_sweep"]:
        extra = [c for c in asked if c["code"] not in adv]
        count += f" and answers {len(asked)}, so {len(extra)} are not in its own list"
    out = [f"# Control codes: {mon['name']}",
           f"<!-- Generated from docs/control-codes/data/{source} by scripts/gen_control_codes.py: do not edit by hand. -->",
           f"DDC/CI control codes (VCP codes) of the {model} monitor, firmware {mon['firmware']}. {count}. {mon.get('intro', '')}".rstrip(),
           "What the columns mean, and which reads are safe: [Control codes](../index.md)."]
    if data.get("do_not_send"):
        out += ["## Do not send", docblocks.table(["What", "Why", "How it is known"],
                [[d["what"], d["why"], EVIDENCE[d["evidence"]]] for d in data["do_not_send"]]),
                "This is not a complete list of harmful messages."]
    maker = [c for c in codes if c["code"] >= "E0"]
    out += ["## Standard codes", docblocks.table(head, [_row(c, adv, names) for c in codes if c["code"] < "E0"])]
    if maker:
        out += ["## The maker's own codes", "`E0` and above are free for each maker: the same number can mean something else elsewhere.",
                docblocks.table(head, [_row(c, adv, names) for c in maker])]
    told = [c for c in codes if c.get("meaning")]
    if told:
        out.append("## Values")
        for c in told:
            out += [f"### Values of {c['code']}",
                    docblocks.table(["Value", c.get("name") or names[c["code"]]["name"]], [[f"`{v}`", t] for v, t in c["meaning"].items()])]
    if mon["notes"]:
        out += ["## Notes", "\n".join(f"* {n}" for n in mon["notes"])]
    out += ["## Its own list", "The codes in the monitor's capability reply. A value in brackets is one it says it accepts.",
            f"```text\ncmds({mon['commands']})\nvcp({mon['vcp']})\n```",
            "## Where this comes from", "\n".join(f"* {s}" for s in mon["sources"])]
    return "\n\n".join(out) + "\n"


def index_blocks(monitors: dict[str, dict], names: dict) -> dict[str, str]:
    rows = []
    for stem, d in monitors.items():
        adv = advertised(d["monitor"]["vcp"])
        got = sum(c["read"] not in ("none", "unknown") for c in d["code"])
        rows.append([f"[{d['monitor']['name']}](monitors/{stem}.md)", d["monitor"]["firmware"], str(len(adv)),
                     str(got) if d["monitor"]["read_sweep"] else "Not all asked",
                     str(sum(c["read"] == "monitor" for c in d["code"])), str(sum(c["set"] == "monitor" for c in d["code"]))])
    same = [[f"`{c}`", n["name"], str(sum(c in advertised(d["monitor"]["vcp"]) for d in monitors.values())) + f" of {len(monitors)}"]
            for c, n in names.items() if n.get("same")]
    return {"monitors": docblocks.table(["Monitor", "Firmware", "Advertised", "Answered in the emulator", "Read on a monitor",
                                         "Set on a monitor"], rows),
            "same": docblocks.table(["Code", "What it is", "Advertised by the monitors here"], same)}


def load(root: Path) -> tuple[dict, dict[str, dict]]:
    names = tomllib.loads((root / "data" / "_names.toml").read_text(encoding="utf-8"))["names"]
    monitors = {}
    for p in sorted((root / "data").glob("*.toml")):
        if p.name.startswith("_"):
            continue
        try:
            data = tomllib.loads(p.read_text(encoding="utf-8"))
            check(data, names)
        except (DataError, tomllib.TOMLDecodeError) as e:
            raise DataError(f"{p.name}: {e}") from e
        monitors[p.stem] = data
    return names, dict(sorted(monitors.items(), key=lambda kv: kv[0] != "dell-up2718q"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if a page is out of date")
    ap.add_argument("--root", type=Path, default=REPO / "docs" / "control-codes", help="another folder, for tests")
    args = ap.parse_args(argv)
    try:
        names, monitors = load(args.root)
    except DataError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    wanted = {args.root / "monitors" / f"{stem}.md": page(d, names, f"{stem}.toml") for stem, d in monitors.items()}
    index = args.root / "index.md"
    text = index.read_text(encoding="utf-8")
    for name, body in index_blocks(monitors, names).items():
        text = docblocks.replace(text, name, body)
    wanted[index] = text
    picture = args.root / "images" / "control-grid.svg"
    if not args.check:
        picture.parent.mkdir(exist_ok=True)
    wanted[picture] = control_grid.picture(names, monitors, {stem: set(advertised(d["monitor"]["vcp"])) for stem, d in monitors.items()})
    orphans = [p for p in (args.root / "monitors").glob("*.md") if p not in wanted]
    for p in orphans:
        print(f"no data file for {p.name}: remove the page or add the data", file=sys.stderr)
    return docblocks.finish(wanted, args.check, args.root, COMMAND) or (1 if orphans else 0)


if __name__ == "__main__":
    sys.exit(main())

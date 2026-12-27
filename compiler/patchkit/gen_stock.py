#!/usr/bin/env python3
"""Write the C header and the linker file with the names of the Dell UP2718Q's program.

    poetry run python -I compiler/patchkit/gen_stock.py            # after a change in stock/api.toml or stock/structs.h
    poetry run python -I compiler/patchkit/gen_stock.py --check    # exit code 1 when a file is out of date

`stock/stock_up2718q.tsv` has one row per function or variable: address, prototype, how sure we are, and why. `stock/api.toml` is the file
to edit: an entry there replaces the row of the same address, or adds one. `stock_up2718q.h` and `.ld` are written from the merged rows.

The names are our own wording. What they rest on is in the last column: reading and running the program, and for many a comparison with the
chip vendor's libraries for related chips. The vendor's own names are not used, and api.toml refuses names in that style.
Functions for HDCP, keys, signatures and power management are not in the files.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import api  # noqa: E402

OUT = HERE / "stock"
TABLE = OUT / "stock_up2718q.tsv"
FUNCTIONS = HERE / "functions.tsv"
SHIFT = 0x3800  # run-time address = address in functions.tsv + SHIFT
COLUMNS = ("name", "address", "kind", "confidence", "size", "prototype", "image_sha256", "evidence")
STD_C = {"memcpy", "memset", "memcmp", "strlen", "strcpy", "strcmp"}
# How names of the chip maker's software look. A name like that does not go into the files.
FOREIGN = re.compile(r"^_*(M[A-Z][a-z]*[_A-Z]|MApp|MApi|MDrv|msAPI|msApp|msDrv|msg[A-Z]|mdrv|mhal|MHal|mapi_|mapp_|HAL|Hal|hal_|MsOS|MSOS|"
                     r"ms_|MST|Mst|drv[A-Z]|api[A-Z]|GE_|GOP_|XC_|SERFLASH|FLASH_|MLOAD|MSPI|Menu_|Sys[A-Z])")
# Not to be patched, by name or subsystem.
BARRED = re.compile(r"hdcp|key|mbox|mailbox|mbx|secure|secu_|sboot|mboot|signature|\bsign\b|verify_image|\brsa|\baes|\bsha1|\bsha256|cipher|"
                    r"crypt|efuse|otp|(^|_)pm(_|$)|\bPM\b|power.?management|power_save|standby|\bdrm\b", re.I)
TYPES = {"u8": "uint8_t", "u16": "uint16_t", "u32": "uint32_t", "u64": "uint64_t", "s8": "int8_t", "s16": "int16_t", "s32": "int32_t",
         "char": "char", "int": "int", "unsigned": "unsigned", "void": "void", "const": "const", "signed": "signed", "short": "short",
         "long": "long", "size_t": "size_t", "float": "float", "double": "double"}
HEAD = """/* Written by compiler/patchkit/gen_stock.py: edit stock/api.toml, not this file.
 * Dell UP2718Q, program M2T102, addresses in memory. A name is `stock_` plus our name for it.
 * The addresses are for one program only, sha256 {sha}
 * How sure we are:
 *   tested     our own C with this prototype behaves the same in the emulator
 *   exercised  called in the emulator with these arguments; the results are as expected
 *   read-*     prototype or type read from the code
 *   name-*     address and name only: no prototype, so C cannot call it
 */"""


def table(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def index_rows() -> list[dict]:
    """Every function of the program: address, size, name, subsystem. Those that must not be patched have no name."""
    return table(FUNCTIONS)


def foreign(word: str) -> bool:
    return word not in STD_C and bool(FOREIGN.match(word))


def rows() -> list[dict]:
    data, sha = api.load(), api.image_sha256()
    by_address = {int(r["address"], 16): r for r in table(TABLE)}
    refused = {int(r["address"], 16) + SHIFT for r in index_rows() if BARRED.search(r["subsystem"])}
    for e in api.entries(data, foreign):
        if e["addr"] in refused or BARRED.search(e["name"]):
            raise SystemExit(f"api.toml {e['name']}: security and power-management code is not patched")
        proto = f"{e['ret']} ({', '.join(e['params']) or 'void'})" if e["kind"] == "func" else e["ctype"] + e["dim"]
        by_address[e["addr"]] = {"name": f"stock_{e['name']}", "address": f"{e['addr']:#x}", "kind": e["kind"], "confidence": e["conf"],
                                 "size": str(e["size"]), "prototype": proto, "image_sha256": sha, "evidence": e["evidence"]}
    out = sorted(by_address.values(), key=lambda r: (int(r["address"], 16), r["name"]))
    if len({r["name"] for r in out}) != len(out):
        raise SystemExit("a name appears twice")
    return out


def declaration(r: dict) -> tuple[str, str]:
    """(group, line of the header)."""
    name, proto = r["name"], r["prototype"]
    note = f"/* {r['address']} {r['confidence']}" + (f", {r['size']} B" if r["size"] != "0" else "") + " */"
    if r["kind"] == "data":
        m = re.fullmatch(r"(.*?)(\[[^\]]*\])?", proto)
        return "data", f"extern {m[1] or 'uint8_t'} {name}{m[2] or ('' if m[1] else '[]')}; {note}"
    if not proto:
        return "bare", f"extern char {name}[]; {note}"
    ret, params = re.fullmatch(r"(.*?) \((.*)\)", proto).groups()
    ends = " __attribute__((noreturn))" if ret.startswith("noreturn ") else ""
    return "calls", f"extern {ret.removeprefix('noreturn ')} {name}({params}){ends}; {note}"


def render() -> dict[str, str]:
    data, sha, merged = api.load(), api.image_sha256(), rows()
    head = HEAD.format(sha=sha)
    groups: dict[str, list[str]] = {"data": [], "calls": [], "bare": []}
    for r in merged:
        group, line = declaration(r)
        groups[group].append(line)
    structs = (OUT / "structs.h").read_text().split("*/", 1)[1].strip()
    header = [head, "#ifndef STOCK_UP2718Q_H", "#define STOCK_UP2718Q_H", "#include <stddef.h>", "#include <stdint.h>", "",
              f'#define STOCK_IMAGE_SHA256 "{sha}"', "", structs, "", *api.type_defs(data), "",
              "/* ---- data ---- */", *groups["data"], "", "/* ---- functions that C can call ---- */", *groups["calls"], "",
              "/* ---- address only ---- */", *groups["bare"], "", "#endif", ""]
    script = [head, *(f"PROVIDE({r['name']} = {r['address']});" for r in merged), ""]
    lines = ["\t".join(COLUMNS), *("\t".join(r[k] for k in COLUMNS) for r in merged), ""]
    return {"stock_up2718q.h": "\n".join(header), "stock_up2718q.ld": "\n".join(script), "stock_up2718q.tsv": "\n".join(lines)}


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--check", action="store_true")
    a = p.parse_args(argv)
    stale = [n for n, t in render().items() if not (OUT / n).is_file() or (OUT / n).read_text() != t]
    if a.check:
        print(f"out of date: {', '.join(stale)}" if stale else "up to date")
        return 1 if stale else 0
    for n, t in render().items():
        (OUT / n).write_text(t)
    print(f"written: {', '.join(stale) or 'nothing changed'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

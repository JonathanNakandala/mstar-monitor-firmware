#!/usr/bin/env python3
"""Write isa_facts.json from the Rust decoder's tables and the counts in stock_census.tsv.

    poetry run python compiler/isa/gen_isa_facts.py           # write the file
    poetry run python compiler/isa/gen_isa_facts.py --check   # exit 1 when it is out of date
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import isa_forms

HERE = Path(__file__).resolve().parent
OUT = HERE / "isa_facts.json"
CENSUS = HERE / "stock_census.tsv"
ORIGIN = ("The names and encodings are those of the opcode table in the vendor's disassembler, taken from the public Binary Ninja plugin "
          "xusheng6/aeon-r2-architecture (MIT). `seen_in_firmware` is this project's own count: forms with 0 were never seen in a firmware file.")


def census():
    """({mnemonic: [count per firmware]}, [firmware])"""
    with CENSUS.open(newline="") as fh:
        rows = list(csv.reader(fh, delimiter="\t"))
    return {r[0]: [int(n) for n in r[1:]] for r in rows[1:]}, rows[0][1:]


def render():
    counts, images = census()
    forms = isa_forms.build_forms()
    unknown = set(counts) - {f["mnemonic"] for f in forms}
    if unknown:
        raise SystemExit(f"stock_census.tsv has names that are not instructions: {sorted(unknown)}")
    for f in forms:
        row = counts.get(f["mnemonic"], [])
        f["seen_in_firmware"] = {"images": sum(1 for n in row if n), "count": sum(row)}
    head = {"schema": "aeon-isa-facts/2", "origin": ORIGIN,
            "sources": isa_forms.source_hashes(), "census_images": images,
            "bit_numbering": "masks cover the whole instruction word, read big-endian; bit 0 is the least significant, "
                             "and the bits of a field are listed most significant first"}
    lines = ",\n".join("  " + json.dumps(f) for f in forms)
    return json.dumps(head, indent=1)[:-2] + ',\n "forms": [\n' + lines + "\n ]\n}\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="write nothing, exit 1 when the file is out of date")
    text = render()
    if ap.parse_args().check:
        return 0 if OUT.is_file() and OUT.read_text() == text else 1
    OUT.write_text(text)
    print(f"{len(json.loads(text)['forms'])} instruction forms")
    return 0


if __name__ == "__main__":
    sys.exit(main())

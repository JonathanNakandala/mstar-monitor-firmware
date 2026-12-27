#!/usr/bin/env python3
"""Write the TableGen and C++ include files of all 508 AEON R2 instructions.

    poetry run python compiler/aeon-llvm/gen_td.py [--out toolchain-work/aeon-llvm-gen]

`compiler/llvm_build.py` runs this for you. It reads:

* `compiler/isa/isa_facts.json`: every opcode and field, and `reloc_types.json` beside it;
* `emulator-rs/data/isa/aeon_r2_confidence.json`: how well each instruction is confirmed, and which are banned;
* `compiler/targets/`: the boards and the calling conventions.

Every instruction is written out for every board. Which ones may be used is decided when the compiler runs (`AeonPolicy.cpp`),
so one build serves all boards. A file is only written when its content changes, so that an unchanged build does nothing.
How the bits are ordered: `design_bit_order.md`.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import td_codegen  # noqa: E402
import td_emit  # noqa: E402
import td_model  # noqa: E402

DEFAULT_OUT = td_model.ROOT / "toolchain-work/aeon-llvm-gen"


def board_ids() -> list[str]:
    """Every board id under compiler/targets/boards (the values `-maeon-board` accepts)."""
    return sorted(p.stem for p in (td_model.ROOT / "compiler/targets/boards").glob("*.json"))


def common_boards(tiered: list[str]) -> list[str]:
    """Boards that may use the common forms by default: those with firmware in the census, except a board with tiers of
    its own (it keeps them), and synthetic boards that ask for it (`instructions: common`). Any other board that asks is
    refused: nothing shows that its firmware uses these forms."""
    sys.path.insert(0, str(td_model.ROOT / "compiler/targets"))
    import target_loader  # noqa: E402

    census = set(td_model.census_boards())
    out = census - set(tiered)
    for p in (td_model.ROOT / "compiler/targets/boards").glob("*.json"):
        overlay = json.loads(p.read_text())
        if overlay.get("instructions") != "common" or p.stem in census:
            continue
        if target_loader.load_profile(td_model.ROOT / overlay["profile"]).get("monitor") != "none":
            raise SystemExit(f"board {p.stem} asks for the common instructions but no firmware of it is in the census")
        out.add(p.stem)
    return sorted(out)


def board_abis() -> tuple[dict, dict[str, str]]:
    """(core file, {board id: ABI variant id}) from the targets layer. A board that has no ABI of its own but inherits the
    `abi` group from another board (bare-aeon) takes that board's variant."""
    sys.path.insert(0, str(td_model.ROOT / "compiler/targets"))
    import target_loader  # noqa: E402

    core = target_loader.load_layer("core", "aeon-r2")
    own, inh = {}, {}
    for b in board_ids():
        ov = target_loader.load_layer("board", b)
        if ov.get("abi"):
            own[b] = ov["abi"]
        elif "abi" in (ov.get("inherits") or {}).get("groups", []):
            inh[b] = ov["inherits"]["board"]
    for b, src in inh.items():
        if src in own:
            own[b] = own[src]
    return core, own


def generate(out: Path) -> dict:
    forms = td_model.load_forms()
    boards = sorted({b for f in forms for b in f.board_tiers})
    out.mkdir(parents=True, exist_ok=True)

    def write(name: str, text: str) -> None:
        path = out / name
        if not path.is_file() or path.read_text() != text:
            path.write_text(text)

    write("AeonGenOperands.td", td_emit.operand_defs(forms))
    write("AeonGenInsts.td", td_emit.insts(forms))
    write("AeonGenLength.inc", td_emit.length_table(forms))
    write("AeonGenPolicy.inc", td_emit.policy(forms, boards, board_ids(), common_boards(boards)))
    write("AeonGenFixups.inc", td_emit.fixups(forms))
    write("AeonGenRelax.inc", td_emit.relax_map(forms))
    core, abis = board_abis()
    write("AeonGenAbi.inc", td_codegen.abi_inc(core, abis))
    write("AeonGenDecodeRules.inc", td_emit.decode_rules(forms))
    rows = [{"mnemonic": f.mnemonic, "size": f.length, "pattern": f.pattern, "group": f.group, "tier": f.tier,
             "ban": f.ban, "gate": f.gate, "gate_status": f.gate_status, "unmapped": f.unmapped,
             "operands": [{"kind": o.kind, "letter": o.letter, "width": o.width, "signed": o.signed, "shift": o.shift,
                           "bits": f.fields[o.letter]["bits"]}
                          for o in f.operands]} for f in forms]
    write("AeonGenForms.json", json.dumps({"schema": "aeon-llvm-forms/2", "boards": boards,
                                                        "forms": rows}, indent=1) + "\n")
    return {"forms": len(forms), "boards": boards}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    r = generate(a.out)
    print(f"wrote {r['forms']} forms to {a.out} (board columns: {', '.join(r['boards'])})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

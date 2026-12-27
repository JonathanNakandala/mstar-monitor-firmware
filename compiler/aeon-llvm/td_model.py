"""One `Form` per instruction, from two files: `compiler/isa/isa_facts.json` (the encodings) and
`emulator-rs/data/isa/aeon_r2_confidence.json` (how well each instruction is confirmed, and the bans).

Operands. The facts list operands in assembly order. A `mem` operand `off(rA)` expands to two operands, the scaled
offset field and the base register in field `A` (checked for every mem form); the printed operand `mem` therefore
becomes the pair (`memoff`, `reg`). Every operand gets the TableGen name `o<letter>` of its field.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FACTS = ROOT / "compiler/isa/isa_facts.json"
RELOC_TYPES = ROOT / "compiler/isa/reloc_types.json"
CONF = ROOT / "emulator-rs/data/isa/aeon_r2_confidence.json"
TIERS = ["T0", "T1", "T2", "T3", "T4"]


@dataclass
class Opnd:
    kind: str          # reg vreg acc queue imm target memoff
    letter: str        # field letter (TableGen operand name is o<letter>)
    width: int = 0
    signed: bool = False
    shift: int = 0
    text: str = ""

    @property
    def name(self) -> str:
        return "o" + (self.letter if self.letter.isalnum() else f"X{ord(self.letter):02x}")

    @property
    def tdtype(self) -> str:
        s = "s" if self.signed else "u"
        return {"reg": "gprnz" if self.letter == "?" else "gpr", "vreg": "vpr", "acc": f"acc{self.width}", "queue": f"queue{self.width}",
                "imm": f"{s}imm{self.width}", "target": f"tgt_{s}{self.width}",
                "memoff": f"moff_{s}{self.width}_s{self.shift}"}[self.kind]


@dataclass
class Form:
    mnemonic: str
    length: int
    pattern: str
    group: str
    table: str
    fields: dict
    operands: list[Opnd]
    nonzero_field: str | None
    tier: str = "T4"
    board_tiers: dict = field(default_factory=dict)
    ban: str | None = None
    gate: str = ""         # the option the original assembler needs for this form ("" = none)
    gate_status: str = ""
    unmapped: list[str] = field(default_factory=list)
    common: bool = False   # present in every firmware image of the census


# Operands the assembler takes but the decoder tables leave out (`bg.btb 3,3,8,1`). They come after the others.
EXTRA_OPERANDS = {"bg.btb": [("imm", "P")], "bg.loop": [("reg", "A")], "bg.loopi": [("imm", "V")]}


def _opnds(f: dict) -> tuple[list[Opnd], list[str]]:
    out: list[Opnd] = []
    for o in f["operands"]:
        fl = f["fields"][o["field"]]
        k = o["kind"]
        if k == "mem":
            assert "A" in f["fields"], f["mnemonic"]
            out.append(Opnd("memoff", o["field"], fl["width"], o["signed"], o["shift"], o["text"]))
            out.append(Opnd("reg", "A", 5, text="rA(mem)"))
        elif k in ("reg", "vreg"):
            out.append(Opnd(k, o["field"], fl["width"], text=o["text"]))
        elif k in ("acc", "queue"):
            out.append(Opnd(k, o["field"], fl["width"], text=o["text"]))
        elif k == "imm":
            assert not o.get("shift"), f["mnemonic"]
            out.append(Opnd("imm", o["field"], fl["width"], o["signed"], 0, o["text"]))
        elif k == "target":
            out.append(Opnd("target", o["field"], fl["width"], o["signed"], o.get("shift", 0), o["text"]))
        else:
            raise ValueError(f"{f['mnemonic']}: operand kind {k}")
    for kind, letter in EXTRA_OPERANDS.get(f["mnemonic"], []):
        out.append(Opnd(kind, letter, f["fields"][letter]["width"], False, 0, "extra"))
    names = [x.letter for x in out]
    assert len(names) == len(set(names)), f["mnemonic"]
    return out, sorted(set(f["fields"]) - set(names))


def load_forms(board_section: str | None = None) -> list[Form]:
    """All 508 forms with tier (of the board section when given, else the core tier), ban and option gate."""
    facts = json.loads(FACTS.read_text())["forms"]
    doc = json.loads(CONF.read_text())
    conf = {r["mnemonic"]: r for r in doc["forms"]}
    common = set(doc["common"]["forms"])
    forms = []
    for f in facts:
        ops, unmapped = _opnds(f)
        c = conf[f["mnemonic"]]
        g = c["gate"]
        form = Form(f["mnemonic"], f["length"], f["pattern"], f["group"], f["table"], f["fields"], ops,
                    f["nonzero_field"], c["tier"], dict(c["boards"]), (c["ban"] or {}).get("reason"),
                    g["option"] or "", g["status"], unmapped)
        form.common = form.mnemonic in common
        if g["status"] == "not_accepted":
            form.gate = "-mhard-float" if form.mnemonic.endswith("df") or "df" in form.mnemonic[3:] else "-msingle-float"
        forms.append(form)
    return forms


def census_boards() -> list[str]:
    """The boards whose firmware is in the census: the forms common to all of it may be used on them."""
    return json.loads(CONF.read_text())["common"]["boards"]


def tier_on(form: Form, section: str | None) -> str:
    return form.board_tiers.get(section, form.tier) if section else form.tier

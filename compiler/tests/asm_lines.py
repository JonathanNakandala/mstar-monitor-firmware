"""Lines of assembly for every instruction form, made from AeonGenForms.json (the table gen_td.py writes).

For each form: one typical line, then each operand alone at its corner values (registers 0, 1, 31 and 32; numbers at and just outside
the range, written in decimal, hex and as a 32-bit value; memory offsets aligned and not; symbols), a wrong number of operands, and a
few random combinations with a fixed seed. A case is (mnemonic, line, label): with label 1 the test puts a label after the line.
"""
from __future__ import annotations

import json
import os
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FORMS = Path(os.environ.get("AEON_LLVM_BIN") or ROOT / "toolchain-work/llvm-build/bin").parents[1] / "aeon-llvm-gen/AeonGenForms.json"
SEED = 20261220


def load_forms(path: Path = FORMS) -> list[dict]:
    return json.loads(path.read_text())["forms"]


def rng(w: int, signed: bool) -> tuple[int, int]:
    return (-(1 << (w - 1)), (1 << (w - 1)) - 1) if signed else (0, (1 << w) - 1)


def mid(o: dict) -> int:
    lo, hi = rng(o["width"], o["signed"])
    return min(hi, max(lo, 5 if o["kind"] != "memoff" else 8 >> (3 - o["shift"] if o["shift"] < 3 else 0)))


def spell(v: int, style: int) -> str:
    if style == 1 and v >= 0:
        return hex(v)
    if style == 2 and v < 0:
        return hex(v & 0xFFFFFFFF)
    if style == 3 and v < 0:
        return "-" + hex(-v)
    return str(v)


def typical(o: dict, slot: int) -> str:
    k = o["kind"]
    if k == "reg":
        return f"r{3 + slot % 5}"
    if k == "vreg":
        return f"v{1 + slot % 5}"
    if k == "acc":
        return "a1"
    if k == "queue":
        return "q1"
    if k == "target":
        return "8"
    if k == "memoff":
        return str(mid(o) << o["shift"] if mid(o) else 0)
    return str(mid(o))


def corners(o: dict, slot: int) -> list[str]:
    k = o["kind"]
    if k == "reg":
        return ["r0", "r1", "r31", "r32", "r3x", "3", "v3"]
    if k == "vreg":
        return ["v0", "v31", "v32", "r3"]
    if k in ("acc", "queue"):
        p = "a" if k == "acc" else "q"
        return [f"{p}0", f"{p}{(1 << o['width']) - 1}", f"{p}{1 << o['width']}", "r1"]
    lo, hi = rng(o["width"], o["signed"])
    if k == "target":
        return ["0", "4", "-4", str(hi), str(hi + 1), str(lo), str(lo - 1), "1", "3", "sym", "sym+8", ".+8"]
    sh = o["shift"] if k == "memoff" else 0
    vals = {lo, lo - 1, hi, hi + 1, 0, 1, -1, (1 << o["width"]) - 1, 1 << o["width"], 1 << (o["width"] - 1)}
    out = []
    for v in sorted(vals):
        for st in (0, 1, 2, 3):
            vv = v << sh
            s = spell(vv, st)
            if s not in out:
                out.append(s)
    if sh:
        out += [str((hi << sh) + 1), str(((hi << sh) + (1 << sh)) if not o["signed"] else lo << sh), "1", "2"]
    out += ["sym", "hi(sym)", "lo(sym)", "hi(0x12345678)", "lo(0x12345678)"]
    return out


def fmt(form: dict, vals: list[str]) -> str:
    """Assembly text from per-operand values (a memoff and its base register form one `off(rA)` item)."""
    parts, ops, i = [], form["operands"], 0
    while i < len(ops):
        if ops[i]["kind"] == "memoff":
            parts.append(f"{vals[i]}({vals[i + 1]})")
            i += 2
        else:
            parts.append(vals[i])
            i += 1
    return form["mnemonic"] + (" " + ",".join(parts) if parts else "")


def typical_line(form: dict) -> str:
    return fmt(form, [typical(o, i) for i, o in enumerate(form["operands"])])


def cases_for(form: dict) -> list[tuple[str, str, int]]:
    """[(mnemonic, line, label_after)] for one form."""
    ops = form["operands"]
    base = [typical(o, i) for i, o in enumerate(ops)]
    out = [fmt(form, base)]
    for i, o in enumerate(ops):
        if o["kind"] == "reg" and i > 0 and ops[i - 1]["kind"] == "memoff":
            continue  # the base register of off(rA) is varied with the offset
        for c in corners(o, i):
            v = list(base)
            v[i] = c
            out.append(fmt(form, v))
    mem = [i for i, o in enumerate(ops) if o["kind"] == "memoff"]
    for i in mem:
        for c in ("r0", "r31", "r32"):
            v = list(base)
            v[i + 1] = c
            out.append(fmt(form, v))
    r = random.Random(f"{SEED}:{form['mnemonic']}")
    for _ in range(4):
        v = []
        for i, o in enumerate(ops):
            k = o["kind"]
            if k in ("reg", "vreg"):
                v.append(f"{'r' if k == 'reg' else 'v'}{r.randrange(32)}")
            elif k in ("acc", "queue"):
                v.append(f"{'a' if k == 'acc' else 'q'}{r.randrange(1 << o['width'])}")
            elif k == "target":
                lo, hi = rng(o["width"], o["signed"])
                v.append(str(r.randint(lo, hi)))
            else:
                lo, hi = rng(o["width"], o["signed"])
                sh = o["shift"] if k == "memoff" else 0
                v.append(str(r.randint(lo, hi) << sh))
        out.append(fmt(form, v))
    if ops:
        out.append(fmt(form, base).rsplit(",", 1)[0] if "," in fmt(form, base) else form["mnemonic"])
        out.append(fmt(form, base) + ",1")
    seen: dict[str, None] = {}
    for c in out:
        seen.setdefault(c)
    has_target = any(o["kind"] == "target" for o in ops)
    res = [(form["mnemonic"], c, 0) for c in seen]
    if has_target:  # a label defined right after the instruction, in the same section
        v = list(base)
        j = next(i for i, o in enumerate(ops) if o["kind"] == "target")
        v[j] = "lab"
        res.append((form["mnemonic"], fmt(form, v), 1))
    return res


def all_cases(forms: list[dict]) -> list[tuple[str, str, int]]:
    out = []
    for f in forms:
        out += cases_for(f)
    return out

"""Write the TableGen and C++ include files from the list of forms."""
from __future__ import annotations

import json

from td_codegen import DEST_FIRST, HDR, semantics  # noqa: F401
from td_model import RELOC_TYPES, TIERS, Form, Opnd


def td_ident(mnemonic: str) -> str:
    return mnemonic.upper().replace(".", "_")


def runs(positions: list[int]) -> list[tuple[int, int, int]]:
    """Contiguous descending runs of msb-first bit positions: [(hi, lo, index of hi in the list)]."""
    out, start = [], 0
    for i in range(1, len(positions) + 1):
        if i == len(positions) or positions[i] != positions[i - 1] - 1:
            out.append((positions[start], positions[i - 1], start))
            start = i
    return out


def body(form: Form) -> list[str]:
    """`let Inst{..}` lines: fixed bits (ignored `.` bits stay unspecified), then field slices of mapped operands."""
    width = form.length * 8
    fixed: list[list] = []
    run = None
    for i, ch in enumerate(form.pattern):
        bit = width - 1 - i
        if ch in "01-":
            v = "1" if ch == "1" else "0"
            if run and run[1] == bit + 1:
                run[1], run[2] = bit, run[2] + v
            else:
                run and fixed.append(run)
                run = [bit, bit, v]
        else:
            run and fixed.append(run)
            run = None
    run and fixed.append(run)
    lines = [f"  let Inst{{{hi}-{lo}}} = 0b{v};" if hi != lo else f"  let Inst{{{hi}}} = 0b{v};" for hi, lo, v in fixed]
    mapped = {o.letter for o in form.operands}
    for letter in sorted(form.fields):
        f = form.fields[letter]
        nm = Opnd("reg", letter).name
        for hi, lo, idx in runs(f["bits"]):
            top, bot = f["width"] - 1 - idx, f["width"] - 1 - idx - (hi - lo)
            isl = f"{hi}-{lo}" if hi != lo else f"{hi}"
            fsl = f"{top}-{bot}" if top != bot else f"{top}"
            val = f"{nm}{{{fsl}}}" if letter in mapped else "0b" + "0" * (hi - lo + 1)
            lines.append(f"  let Inst{{{isl}}} = {val};")
    return lines


def operand_defs(forms: list[Form]) -> str:
    """AsmOperandClass and Operand defs for every operand type used by some form."""
    seen: dict[str, Opnd] = {}
    for f in forms:
        for o in f.operands:
            if o.kind not in ("reg", "vreg"):
                seen.setdefault(o.tdtype, o)
    out = [HDR]
    # Status registers named by the machine-description flags of the instructions (the compare flag F and the carry CY).
    # Their asm names cannot be a symbol, so the assembler never reads one as a register.
    out.append('def F : AeonReg<0, "%f">;\ndef CY : AeonReg<1, "%cy">;\n')
    # Register operands: any register slot takes rN, vN, aN or qN (the number is what counts)
    for nm, cls, pred in (("gpr", "GPR", "isRegLike<32>"), ("gprnz", "GPR", "isRegLikeNZ<32>"), ("vpr", "VPR", "isRegLike<32>")):
        out.append(f"def {nm.upper()}AsmOperand : AsmOperandClass {{\n  let Name = \"{nm.upper()}Reg\"; let PredicateMethod = \"{pred}\";\n"
                   f"  let RenderMethod = \"add{cls}Operands\"; let DiagnosticType = \"Invalid{nm.upper()}\";\n}}")
        out.append(f"def {nm} : RegisterOperand<{cls}> {{ let ParserMatchClass = {nm.upper()}AsmOperand; }}")
    for name in sorted(seen):
        o = seen[name]
        cls = name[0].upper() + name[1:]
        s = "1" if o.signed else "0"
        if o.kind == "imm":
            pred, rend, enc, dec, prt = f"isSImm<{o.width}>" if o.signed else f"isUImm<{o.width}>", "addImmOperands", \
                "getImmOpValue", f"decode{'S' if o.signed else 'U'}Imm<{o.width}>", "printImm"
        elif o.kind == "memoff":
            pred, rend, enc, dec, prt = f"isMemOff<{s},{o.width},{o.shift}>", "addImmOperands", \
                f"getImmOpValueS{o.shift}", f"decodeMemOff<{s},{o.width},{o.shift}>", "printImm"
        elif o.kind == "target":
            pred, rend, enc, dec, prt = "isTarget", "addExprOperands", "getTargetOpValue", \
                f"decodeTarget<{s},{o.width}>", "printTarget"
        else:  # acc, queue
            k = "Acc" if o.kind == "acc" else "Queue"
            pred, rend, enc, dec, prt = f"is{k}<{o.width}>", "addImmOperands", "getImmOpValue", \
                f"decodeUImm<{o.width}>", f"print{k}"
        out.append(f"def {cls}Operand : AsmOperandClass {{\n  let Name = \"{cls}\"; let RenderMethod = \"{rend}\";\n"
                   f"  let PredicateMethod = \"{pred}\"; let DiagnosticType = \"Invalid{cls}\";\n}}")
        out.append(f"def {name} : Operand<i32> {{\n  let ParserMatchClass = {cls}Operand; let EncoderMethod = \"{enc}\";\n"
                   f"  let DecoderMethod = \"{dec}\"; let PrintMethod = \"{prt}\";\n}}")
    return "\n".join(out) + "\n"


def asm_string(form: Form) -> str:
    """Assembly syntax: operands in printed order; `off(rA)` for a memory pair."""
    parts, ops, i = [], form.operands, 0
    while i < len(ops):
        o = ops[i]
        if o.kind == "memoff":
            parts.append(f"${{{o.name}}}(${{{ops[i + 1].name}}})")
            i += 2
        else:
            parts.append(f"${o.name}")
            i += 1
    return form.mnemonic + ("\\t" + ",".join(parts) if parts else "")


# Code generation: a form whose first operand is the destination register gets it as an `outs` operand, and every
# form gets the machine-description flags the code generator needs (mayLoad, mayStore, branch and call kinds, the F and
# CY registers). Operand order is unchanged (outs first, then ins, same as the asm string), so the encoder, the
# assembler and the disassembler see the same MCInst. Only the destination-first forms below are split; every other
# form keeps an empty `outs`.
def insts(forms: list[Form]) -> str:
    out = [HDR]
    for f in forms:
        ops = [f"{o.tdtype}:${o.name}" for o in f.operands]
        if f.mnemonic in DEST_FIRST and f.operands and f.operands[0].kind in ("reg", "vreg"):
            outs, ins = f"(outs {ops[0]})", ", ".join(ops[1:])
        else:
            outs, ins = "(outs)", ", ".join(ops)
        sz = f.length * 8
        out.append(f"def {td_ident(f.mnemonic)} : AeonI{sz}<{outs}, (ins {ins}), \"{asm_string(f)}\"> {{")
        for s in semantics(f):
            out.append(f"  let {s};")
        out.append(f"  // pattern {f.pattern} (msb first), table {f.table}, group {f.group}")
        for letter in sorted(f.fields):
            out.append(f"  bits<{f.fields[letter]['width']}> {Opnd('reg', letter).name};")
        out.extend(body(f))
        if f.nonzero_field:
            out.append("  // nonzero_field: decoder rule in AeonDisassembler.cpp (kNonZeroField)")
        out.append("}\n")
    return "\n".join(out)


def length_table(forms: list[Form]) -> str:
    table = []
    for b in range(256):
        lens = set()
        for f in forms:
            ok = all(not ((ch in "01" and int(ch) != (b >> (7 - i)) & 1) or (ch == "-" and (b >> (7 - i)) & 1))
                     for i, ch in enumerate(f.pattern[:8]))
            if ok:
                lens.add(f.length)
        assert len(lens) <= 1, f"first byte {b:#04x} claimed by lengths {sorted(lens)}"
        table.append(lens.pop() if lens else 0)
    rows = [", ".join(str(v) for v in table[i:i + 16]) + "," for i in range(0, 256, 16)]
    return HDR + "\n".join(rows) + "\n"


def policy(forms: list[Form], boards: list[str], all_boards: list[str], common_boards: list[str]) -> str:
    """One row per form: opcode, mnemonic, length, group, tier per board, ban reason (or empty), option gate,
    and whether the form is common to every firmware image of the census."""
    assert len(boards) <= 4, "AeonPolicyRow::BoardTier holds four board columns"
    out = [HDR, "// kBoards: board sections with their own tier column (99 = unused column); a form without a board row "
           "inherits the core tier."]
    out.append("static const char *const kBoards[] = {" + ", ".join(json.dumps(b) for b in boards) + "};")
    out.append(f"static const unsigned kNumBoards = {len(boards)};")
    out.append("// kAllBoards: every board id of compiler/targets/boards.")
    out.append("static const char *const kAllBoards[] = {" + ", ".join(json.dumps(b) for b in all_boards) + "};")
    out.append(f"static const unsigned kNumAllBoards = {len(all_boards)};")
    out.append("// kCommonBoards: boards that may use the common forms without an option (this is not a tier).")
    out.append("static const char *const kCommonBoards[] = {" + ", ".join(json.dumps(b) for b in common_boards) + "};")
    out.append("static const AeonPolicyRow kPolicy[] = {")
    for f in forms:
        tiers = ", ".join([str(TIERS.index(f.board_tiers.get(b, f.tier))) for b in boards]
                          + ["99"] * (4 - len(boards)))
        out.append(f"  {{Aeon::{td_ident(f.mnemonic)}, {json.dumps(f.mnemonic)}, {f.length}, {json.dumps(f.group)}, "
                   f"{TIERS.index(f.tier)}, {{{tiers}}}, {json.dumps(f.ban or '')}, {json.dumps(f.gate)}, "
                   f"{json.dumps(f.gate_status)}, {json.dumps(f.nonzero_field or '')}, {str(f.common).lower()}}},")
    out.append("};")
    return "\n".join(out) + "\n"


def reloc_types() -> dict[tuple, tuple]:
    """{(mnemonic, operand, specifier): (type, byte offset)} from reloc_types.json."""
    return {(r["mnemonic"], r["operand"], r["specifier"]): (r["type"], r["offset"])
            for r in json.loads(RELOC_TYPES.read_text())["rows"]}


def _fixup_key(f: Form, i: int, o) -> tuple | None:
    """The fixup descriptor key (length, lowest bit, width, signed, pcrel, shift) of operand i of f, None when the operand
    takes no symbol here (not an immediate, or a split field, or the bg.btb exception)."""
    if o.kind not in ("imm", "memoff", "target"):
        return None
    if f.mnemonic == "bg.btb" and i == 3:
        return None  # the original assembler takes a symbol here (type 154); this one refuses it
    rs = runs(f.fields[o.letter]["bits"])
    if len(rs) != 1:
        return None
    _, lo, _ = rs[0]
    return (f.length, lo, o.width, int(o.signed), int(o.kind == "target"), o.shift)


def fixups(forms: list[Form]) -> str:
    """Fixup descriptors (one per distinct (length, lowest bit, width, signed, pcrel, shift) of a contiguous operand
    field) and the fixup sites: one per (opcode, operand index) with the relocation type for no specifier,
    hi(), lo() and _hi() (0 = no symbol allowed there). The fixup kind is the site index."""
    rel = reloc_types()
    descs: dict[tuple, int] = {}
    rows = []
    used = set()
    for f in forms:
        for i, o in enumerate(f.operands):
            key = _fixup_key(f, i, o)
            if key is None:
                continue
            lo = key[1]
            idx = descs.setdefault(key, len(descs))
            types = []
            for spec in ("none", "hi", "lo", "uhi"):
                t = rel.get((f.mnemonic, i, spec))
                if t:
                    used.add((f.mnemonic, i, spec))
                    byte = f.length - 1 - (lo + o.width - 1) // 8
                    assert t[1] == byte, f"{f.mnemonic} operand {i}: relocation offset {t[1]} != field byte {byte}"
                types.append(t[0] if t else 0)
            regmask = sum(1 << b for q in f.operands if q.kind in ("reg", "vreg") for b in f.fields[q.letter]["bits"])
            rows.append(f"  {{Aeon::{td_ident(f.mnemonic)}, {i}, {idx}, {{{', '.join(map(str, types))}}}, 0x{regmask:x}u}},")
    missing = sorted(set(rel) - used)  # a symbol in a split field: not supported here
    assert all(m in ("bg.pamac", "bg.btb") for m, _, _ in missing), missing
    out = [HDR, "static const FixupDesc kFixupDescs[] = {  // length, low bit, width, signed, pcrel, shift"]
    for key in descs:
        out.append("  {" + ", ".join(str(k) for k in key) + "},")
    out += ["};", "static const FixupMap kFixupMap[] = {  // opcode, operand index, descriptor, reloc type none/hi/lo/_hi"]
    return "\n".join(out + rows + ["};"]) + "\n"


def relax_map(forms: list[Form]) -> str:
    """bn.X -> bg.X for the branches that are widened when a label is out of range (l.X, b.bf, b.bnf),
    bt.X -> bn.X (bt.j only: `b.j` goes bt, bn, bg), and bg.cond -> the macro AEON_LMACRO (a compare, `bn.sf..`, and
    a bf branch) when even bg does not reach; kMacroSf gives the compare of each macro-able bg form."""
    names = {f.mnemonic: f for f in forms}
    rows, macro = [], []
    for f in forms:
        pre = f.mnemonic[:3]
        if pre not in ("bt.", "bn.") or not any(o.kind == "target" for o in f.operands):
            continue
        g = names.get(("bn." if pre == "bt." else "bg.") + f.mnemonic[3:])
        if g and [o.kind for o in g.operands] == [o.kind for o in f.operands]:
            rows.append(f"  {{Aeon::{td_ident(f.mnemonic)}, Aeon::{td_ident(g.mnemonic)}}},")
    for f in forms:
        if not f.mnemonic.startswith("bg.b") or f.mnemonic.startswith(("bg.bf", "bg.bnf", "bg.btb")):
            continue
        sf = names.get("bn.sf" + f.mnemonic[4:])
        if sf and [o.kind for o in sf.operands] == [o.kind for o in f.operands if o.kind != "target"]:
            rows.append(f"  {{Aeon::{td_ident(f.mnemonic)}, Aeon::AEON_LMACRO}},")
            macro.append(f"  {{Aeon::{td_ident(f.mnemonic)}, Aeon::{td_ident(sf.mnemonic)}}},")
    return (HDR + "static const unsigned kRelax[][2] = {  // narrow form, wide form\n" + "\n".join(rows) + "\n};\n"
            "static const unsigned kMacroSf[][2] = {  // bg compare-and-branch form, its bn compare\n" + "\n".join(macro) + "\n};\n")


def decode_rules(forms: list[Form]) -> str:
    """Decoder rules the TableGen decoder cannot express: the form is rejected when the field is zero (bg.lbs)."""
    rows = []
    for f in forms:
        if f.nonzero_field:
            bits = f.fields[f.nonzero_field]["bits"]
            assert bits == list(range(bits[0], bits[0] - len(bits), -1)), f.mnemonic
            rows.append(f"  {{Aeon::{td_ident(f.mnemonic)}, {bits[-1]}, {len(bits)}}},  // field {f.nonzero_field}")
    return HDR + "static const DecodeRule kDecodeRules[] = {  // opcode, low bit, width\n" + "\n".join(rows) + "\n};\n"

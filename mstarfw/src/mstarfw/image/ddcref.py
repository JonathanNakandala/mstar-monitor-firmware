"""Read-only reference of the DDC/CI vendor sub-commands per firmware family shipped as JSON data.

Data: `mstarfw/data/ddc/subcommands.json` and `families.json`, from a reading of each firmware's dispatch
code. This module only looks things up. It has NO transport:
nothing here (or anywhere in mstarfw) opens a device, a bus or a port; a test asserts it. Safety classes come from that reading
(`read-only`, `writes-state`, `dangerous`; `unclassified` where it gives none) and are documentation, not advice to send anything.
Evidence tags ([C]/[I]/[U], or the table's own combined text such as "C flow, I meaning") are carried unchanged.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources

from mstarfw.core.errors import MstarfwError
from mstarfw.image.model import FirmwareImage
from mstarfw.report.model import RANK

FAMILIES = ("ktc", "gp27u", "dough", "lg", "dell")
# Lint-only MStar families (no sub-command table of their own; the KTC table is used by analogy, risk.json `mstar_gate.analogy`).
# Named explicitly with `--family`; never part of the default family list, so default output is unchanged.
POLICY_FAMILIES = ("hp", "lg27gl850")
SAFETY = ("read-only", "writes-state", "dangerous", "unclassified")
TIER_ORDER = {"dispatch": 0, "tier1": 0, "tier2": 1, "tier3": 2}


@lru_cache(maxsize=None)
def _load(name: str) -> dict:
    return json.loads(resources.files("mstarfw").joinpath(f"data/ddc/{name}").read_text(encoding="utf-8"))


def families() -> dict:
    return _load("families.json")


def rows(family: str | None = None) -> list[dict]:
    data = _load("subcommands.json")["rows"]
    return [r for r in data if family is None or r["family"] == family]


def source() -> str:
    return _load("subcommands.json")["source"]


def parse_family(text: str) -> str:
    t = text.strip().lower().replace("-", "").replace(" ", "")
    alias = {"cooler": "gp27u", "coolermaster": "gp27u", "ktc": "ktc", "m27p20": "ktc", "gp27u": "gp27u", "dough": "dough", "lg": "lg",
             "28mq780": "lg", "dell": "dell", "up2718q": "dell"}
    for k, v in alias.items():
        if t.startswith(k):
            return v
    raise MstarfwError(f"unknown DDC family {text!r}; use one of {', '.join(FAMILIES)} or a firmware image")


def parse_lint_family(text: str) -> str:
    """Like `parse_family`, plus the lint-only families `hp` and `lg27gl850` (checked first: `lg27gl850` also starts with `lg`)."""
    t = text.strip().lower().replace("-", "").replace(" ", "").replace("_", "")
    if t in ("hp", "hpu28", "u28"):
        return "hp"
    if t in ("lg27gl850", "27gl850", "gl850", "lg27gl850b"):
        return "lg27gl850"
    return parse_family(text)


def detect_family(img: FirmwareImage) -> tuple[str, str]:
    """(family, basis) of an image from its identity strings, or MstarfwError. [I]: strings, not a proof the vendor table matches."""
    app = img.app.content
    for pat, fam in ((rb"M2720 \d", "ktc"), (rb"28MQ780", "lg"), (rb"UT1000Q2", "gp27u"), (rb"ES07D0\d|LM270WR8", "dough"),
                     (rb"UP2718Q", "dell")):
        m = re.search(pat, app)
        if m:
            return fam, f"application string {m.group(0).decode('latin-1')!r}"
    raise MstarfwError("cannot tell the DDC family of this image from its strings; pass a family name "
                       f"({', '.join(FAMILIES)}) instead of an image. For the command codes the file itself lists: mstarfw matrix FILE --only vcp")


def resolve(arg: str, member: str | None = None) -> tuple[str, str]:
    """A family name or an image path -> (family, basis)."""
    try:
        return parse_family(arg), "family name"
    except MstarfwError:
        pass
    try:
        return detect_family(FirmwareImage.read(arg, member))
    except (OSError, MstarfwError) as e:
        if isinstance(e, MstarfwError) and "cannot tell" in str(e):
            raise
        raise MstarfwError(f"{arg!r} is neither a DDC family ({', '.join(FAMILIES)}) nor a readable firmware image: {e}") from e


def tier1(family: str) -> dict[str, dict]:
    """sub (two hex digits) -> row of the tier-1 vendor table (for the Dell: its dispatch table)."""
    return {r["sub"]: r for r in rows(family) if r["tier"] in ("tier1", "dispatch")}


def overlap(a: str, b: str) -> list[str]:
    return sorted(set(tier1(a)) & set(tier1(b)))


def other_tier_overlap(a: str, b: str) -> list[str]:
    """Numbers shared outside tier 1 (derived from the same tables, not stated by the comparison)."""
    sa = {r["sub"] for r in rows(a)}
    sb = {r["sub"] for r in rows(b)}
    return sorted((sa & sb) - set(overlap(a, b)))


def relation(a: str, b: str, sub: str) -> str:
    """What the cross-firmware matrix says about `sub`, as `a: ... | b: ...` (matrix columns are KTC-relative)."""
    cell = families()["cross_matrix"].get(sub)
    if cell is None:
        return ""
    if "dell" in (a, b):
        return cell["dell_relation"]
    return f"{a}: {cell[a]} | {b}: {cell[b]}"


def compare(a: str, b: str) -> dict:
    ta, tb = tier1(a), tier1(b)
    shared = overlap(a, b)
    entries = []
    for s in shared:
        entries.append({"sub": s, a: _brief(ta[s]), b: _brief(tb[s]), "relation": relation(a, b, s),
                        "same_class": ta[s]["safety"] == tb[s]["safety"]})
    return {"a": a, "b": b, "only_a": sorted(set(ta) - set(tb)), "only_b": sorted(set(tb) - set(ta)), "shared": entries,
            "other_tier_shared": other_tier_overlap(a, b), "gate_a": gate_note(a), "gate_b": gate_note(b)}


def _brief(r: dict) -> dict:
    return {k: r[k] for k in ("tier", "handler", "safety", "what", "tag")}


def gate_note(family: str) -> str:
    f0f1 = families()["f0_f1"]
    return f0f1["dell"] if family == "dell" else f0f1["mstar"]


# ---- lint: static classification of command lines (reference data only; nothing is sent anywhere) -------------------------


@dataclass
class Cmd:
    line: int
    text: str
    opcode: int | None = None  # None: a `sub` line (opcode not stated)
    sub: int | None = None
    args: list[int] = field(default_factory=list)
    error: str = ""
    caps: str = ""  # a capability string line (starts with `(`), checked by `caps_findings`, not by `evaluate`


@dataclass
class Verdict:
    severity: str
    code: str
    cls: str  # read, write, DANGEROUS, no-effect, unverified
    text: str
    tag: str = ""
    handler: str = ""


def risk() -> dict:
    return _load("risk.json")


def _byte(tok: str) -> int | None:
    return int(tok, 16) if re.fullmatch(r"(0x)?[0-9a-f]{1,2}", tok) else None


def parse_line(no: int, raw: str) -> Cmd | None:
    """One script line -> Cmd (None for blank/comment). Forms: `F0 79`, `51 82 F0 79 [cs]` (raw frame, optional 6E), `sub F7`."""
    text = re.split(r"[#;]", raw, maxsplit=1)[0].strip()
    if not text:
        return None
    if text.startswith("("):
        return Cmd(no, text, caps=text)
    toks = [t for t in re.split(r"[\s,]+", text.lower()) if t]
    cmd, sub_line = Cmd(no, text), toks[0] == "sub"
    vals = [_byte(t) for t in toks[1:]] if sub_line else [_byte(t) for t in toks]
    if None in vals or not vals:
        cmd.error = "expected hex bytes (opcode and sub-command), a raw frame starting 51, or `sub XX`"
        return cmd
    if sub_line:
        cmd.sub, cmd.args = vals[0], vals[1:]
        return cmd
    vals = vals[1:] if vals[:2] == [0x6E, 0x51] else vals
    if vals[0] == 0x51:
        if len(vals) < 3 or not vals[1] & 0x80:
            cmd.error = "raw frame needs a length byte (0x80|n) and an opcode after 51"
            return cmd
        n, vals = vals[1] & 0x7F, vals[2:]
        if len(vals) == n + 1:
            vals = vals[:-1]  # trailing checksum
        elif len(vals) != n:
            cmd.error = f"length byte says {n} payload byte(s), the line has {len(vals)}"
            return cmd
    cmd.opcode = vals[0]
    if cmd.opcode in (0xF0, 0xF1, 0xCC):
        if len(vals) < 2:
            cmd.error = f"vendor opcode {cmd.opcode:02X} without a sub-command byte"
            return cmd
        cmd.sub, cmd.args = vals[1], vals[2:]
    else:
        cmd.args = vals[1:]
    return cmd


_FUSED_CMDS = re.compile(r"([A-Za-z_][A-Za-z0-9_]*?)cmds\(")


def caps_findings(caps: str) -> list[Verdict]:
    """Static check of one MCCS capability string: a vendor word fused to `cmds(` (seen in KTC, GP27U, Samsung and LG strings)
    hides the `cmds` tag from a strict parser. Not a safety rule: it says nothing about any VCP code."""
    out = []
    for m in _FUSED_CMDS.finditer(caps):
        out.append(Verdict("warn", "ddc-caps-fused-tag", "caps",
                           f"capability string: `{m.group(1)}` is fused to `cmds(`, so a strict MCCS parser finds no `cmds` tag "
                           "(missing separator or model(...) in the string builder)", "[I]"))
    return out


def parse_script(text: str) -> list[Cmd]:
    return [c for i, raw in enumerate(text.splitlines(), 1) if (c := parse_line(i, raw))]


def _lookup(family: str, sub: int) -> dict | None:
    best = None
    for r in rows(family):
        if int(r["sub"], 16) == sub and (best is None or TIER_ORDER[r["tier"]] < TIER_ORDER[best["tier"]]):
            best = r
    return best


def _brief_what(r: dict) -> str:
    w = r["what"].split(":")[0]
    if r["family"] == "dell" and re.match(r"(calls|no calls|0x)", w):
        w = r["what"] if "_" in r["what"] else "handler body not traced"
    return w if len(w) <= 70 else w[:67] + "..."


def _tag(t: str) -> str:
    return t if t.startswith("[") else f"[{t}]"


def _by_safety(r: dict, extra: str = "") -> Verdict:
    k, sub = risk(), r["sub"]
    sp = k["special_subs"].get(sub) if r["tier"] in ("tier1", "dispatch") and r["family"] != "dell" else None
    sev = (sp or {}).get("severity") or k["severity_by_safety"][r["safety"]]
    code = (sp or {}).get("code") or k["default_code"][r["safety"]]
    what = sp["text"] if sp else _brief_what(r)
    return Verdict(sev, code, k["class_word"][r["safety"]], f"sub {sub} ({r['tier']}): {what}{extra}", _tag((sp or {}).get("tag") or r["tag"]), r["handler"])


def _opcode_row(op: int, group: str) -> Verdict | None:
    e = risk()["opcodes"].get(f"{op:02x}")
    e = e and (e.get(group) or e.get("all"))
    return e and Verdict(e["severity"], e["code"], e["cls"], f"opcode {op:02X}: {e['text']}", e["tag"])


def _policy_text(family: str, sub: str) -> tuple[str, str, str]:
    """(code, text, tag) of a policy row (CC D0, D1, D2) for one family."""
    pol = risk()["cc_policy"]["subs"][sub]
    dell = family == "dell"
    text = pol["text"] if dell else pol["mstar_text"]
    return pol["code"], text if "project policy" in text else text + "; project policy", pol["tag_dell" if dell else "tag_mstar"]


def _mstar_cc(family: str, cmd: Cmd, extra: str = "") -> Verdict:
    """CC on an MStar family: the opcode that enters the vendor sub-command tiers. Project policy: D0, D1, D2 are DANGEROUS."""
    k = risk()
    table = k["mstar_gate"]["analogy"].get(family, family)
    r = _lookup(table, cmd.sub)  # type: ignore[arg-type]
    if r is None:
        return Verdict("info", "ddc-no-effect", "no-effect", f"sub {cmd.sub:02x}: no handler in the known tables, the router or table default returns 0{extra}", "[C]")
    sub = r["sub"]
    if sub in k["cc_policy"]["subs"] and r["tier"] in ("tier1", "dispatch"):
        code, text, tag = _policy_text(family, sub)
        return Verdict("fail", code, "DANGEROUS", f"sub {sub} ({r['tier']}): {text}{extra}", tag, r["handler"])
    v = _by_safety(r, extra)
    if family in k["mstar_gate"]["analogy"]:
        v.tag = "[I]"
        v.text += k["mstar_gate"]["analogy_note"]
    return v


def _mstar(family: str, cmd: Cmd) -> Verdict:
    """MStar: CC enters the tiers, F0 and F1 return 0 [C, emulator].
    Not emulator-verified (Dough, HP, 27GL850): F0 and F1 are kept at the CC verdict, so nothing is weakened without evidence."""
    g = risk()["mstar_gate"]
    if cmd.opcode != 0xF0 and cmd.opcode != 0xF1:  # CC, or no opcode stated (`sub XX`): the worse case is the one that enters the tiers
        return _mstar_cc(family, cmd)
    if family in g["f0f1_families_emulator"]:
        return Verdict(**{k2: g["f0f1_noeffect"][k2] for k2 in ("severity", "code", "cls", "text", "tag")})
    v = _mstar_cc(family, cmd, g["f0f1_conservative_note"])
    if cmd.opcode == 0xF1 and v.code == "ddc-write":
        v.code = "ddc-f1-write"
    return v


def _dell_cc(cmd: Cmd) -> Verdict:
    e = risk()["dell_cc"].get(f"{cmd.sub:02x}")
    if e is not None and f"{cmd.sub:02x}" in risk()["cc_policy"]["subs"]:
        code, text, tag = _policy_text("dell", f"{cmd.sub:02x}")
        return Verdict(e["severity"], code, e["cls"], f"Dell {text}", tag)
    if e is None:
        return Verdict("warn", "ddc-unknown-sub", "unverified", f"Dell CC {cmd.sub:02X}: not classified (the CC tier was not traced)", "[U]")
    return Verdict(e["severity"], e["code"], e["cls"], e["text"], e["tag"])


def _dell_one(op: int, sub: int, r: dict) -> Verdict:
    gate = r["opcode_gate"]
    kind = "none" if gate.startswith("none") else "f0only" if gate.startswith("F0 only") else "f1only" if gate.startswith("F1 only") else "f0first" if gate.startswith("F0") else ""
    if kind == "":
        return Verdict("warn", "ddc-unclassified", "unverified", f"sub {sub:02x}: opcode gating not recorded", "[U]")
    if kind == "none":
        return _by_safety(r, "; the opcode is ignored: F0 and F1 do the same")
    if op == {"f0only": 0xF0, "f0first": 0xF0, "f1only": 0xF1}[kind]:
        return _by_safety(r)
    if kind == "f0first":  # F1 takes the reply path
        return Verdict("info", "ddc-read-inferred", "read", f"sub {sub:02x}: F1 takes the reply path (F0 writes, F1 reads); this sub's read was not retraced", "[I]")
    return Verdict("info", "ddc-no-effect", "no-effect", f"sub {sub:02x}: F{op & 1:X} returns 0 at once ({'needs F0' if kind == 'f0only' else 'needs F1'})", "[C]")


def _dell(cmd: Cmd) -> Verdict:
    if cmd.opcode == 0xCC:
        return _dell_cc(cmd)
    sub = cmd.sub  # type: ignore[assignment]
    if sub > int(risk()["dell_max_sub"], 16):
        return Verdict("info", "ddc-no-effect", "no-effect", f"sub {sub:02x}: the Dell dispatcher rejects sub-commands above 0xb5", "[C]")
    r = tier1("dell").get(f"{sub:02x}")
    if r is None:
        return Verdict("warn", "ddc-unknown-sub", "unverified", f"sub {sub:02x}: not in the Dell table, effect unverified", "[U]")
    ops = (cmd.opcode,) if cmd.opcode in (0xF0, 0xF1) else (0xF0, 0xF1)
    vs = [_dell_one(op, sub, r) for op in ops]
    if len(vs) == 1:
        return vs[0]
    w = max(vs, key=lambda v: RANK[v.severity])
    return Verdict(w.severity, w.code, w.cls, f"{w.text} (F0: {vs[0].cls}, F1: {vs[1].cls}; opcode not stated)", w.tag)


def evaluate(cmd: Cmd, family: str) -> Verdict:
    """The verdict of one command line for one family. Never sends anything."""
    if cmd.opcode is not None and cmd.opcode not in (0xF0, 0xF1, 0xCC):
        hint = "; this is a sub-command number: write `F0 XX` or `sub XX`" if any(_lookup(f, cmd.opcode) for f in FAMILIES) else ""
        return _opcode_row(cmd.opcode, "mstar" if family != "dell" else "dell") or Verdict(
            "warn", "ddc-unknown-opcode", "unverified", f"opcode {cmd.opcode:02X}: not in the known dispatch chain, effect unverified{hint}", "[U]")
    if family not in FAMILIES + POLICY_FAMILIES:
        raise MstarfwError(f"unknown DDC family {family!r}")
    return _dell(cmd) if family == "dell" else _mstar(family, cmd)


def script_findings(cmds: list[Cmd], family: str) -> list[Verdict]:
    """Whole-script rules: staging plus a flash command is the complete remote re-flash path (MStar families only; reached with CC)."""
    rule = risk()["reflash_rule"]
    ops = (None, 0xCC) if family in risk()["mstar_gate"]["f0f1_families_emulator"] else (None, 0xCC, 0xF0, 0xF1)  # F0/F1 count only where not shown inert
    subs = {f"{c.sub:02x}" for c in cmds if c.sub is not None and c.opcode in ops and not c.error}
    if family != "dell" and subs & set(rule["flash"]) and subs & set(rule["stage"]):
        return [Verdict("fail", "ddc-reflash-path", "DANGEROUS", rule["text"], "[C]")]
    return []

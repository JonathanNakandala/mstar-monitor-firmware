"""Lint rule registry: every check `mstarfw check` can report is a Rule with an id, a severity, a
rationale and an evidence tag.

Two kinds of rule:
  * built-in rules (`default=True`): the findings `image/lint.py` has always produced. They are described here and
    selected by the id of their finding code (`rule_of`); the check output with the default selection is byte-identical
    to what it was before the registry existed.
  * extra rules (`default=False`): new checks that live in this package (`checksums`, `regions`, `glyphs`, `index`).
    They only run when selected (`--select`), or, for the `index-*` rules, when an index is passed (`--index`).

`resolve(select, ignore, has_index)` turns the option lists into the ordered list of rules to run. Tokens are rule ids
or the groups `all`, `default`, `extra`, `index`. `run(...)` lints an image and returns a `lint.Report` whose
findings are filtered to the selected rules; the exit code is derived from what is left (0 ok, 1 warnings, 2 failures).
Offline, read only: nothing here writes anything.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from mstarfw.core.errors import MstarfwError
from mstarfw.image import layout as layout_mod
from mstarfw.image import lint


@dataclass
class Context:
    """What an extra rule gets: the image bytes, its tolerant layout and the optional index inputs."""

    data: bytes
    layout: layout_mod.Layout
    index_path: str | None = None
    index_code_end: int | None = None  # label bound for code (Dell: 0x2e4fc0); default is the end of the inflated application
    index_accepted: frozenset[int] = frozenset()  # labels whose overlap is accepted by design
    cache: dict = field(default_factory=dict)  # per-run memo shared by the rules of one group


Check = Callable[[Context], list[lint.Finding]]


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str  # the worst level the rule can report: info, warn or fail
    rationale: str
    evidence: str  # [C] / [I] / [U]
    default: bool = True
    check: Check | None = None  # None for built-in rules (their findings come from lint.lint)
    group: str = ""  # "index" for the index rules

    def as_dict(self) -> dict:
        return {"id": self.id, "severity": self.severity, "evidence": self.evidence, "default": self.default,
                "group": self.group or ("default" if self.default else "extra"), "rationale": self.rationale}


REGISTRY: dict[str, Rule] = {}


def register(rule: Rule) -> Rule:
    if rule.id in REGISTRY:
        raise ValueError(f"duplicate rule id {rule.id}")
    REGISTRY[rule.id] = rule
    return rule


_PART_BOUNDS = re.compile(r"part-[0-9a-f]{4}-bounds$")
_PART = re.compile(r"part-[0-9a-f]{4}$")


def rule_of(code: str) -> str:
    """The rule a finding code belongs to (the code itself for every rule except the per-partition ones)."""
    if _PART_BOUNDS.match(code):
        return "partition-bounds"
    if _PART.match(code):
        return "partition-integrity"
    if code.startswith("against"):
        return "against"
    if code in ("table-magic", "descriptor", "table-count") or code.startswith("table-row-"):
        return "layout"
    if code in ("descriptor-prefix", "descriptor-end"):
        return "descriptor-range"
    if code == "held-back":
        return "partition-integrity"
    if code == "boot-range":
        return "boot-crc32"
    if code in ("part-packing", "trailer-position"):
        return "partition-packing"
    if code in ("possible-signature", "update-package"):
        return "trailer-signature"
    return code


def _builtins() -> None:
    d = [
        ("layout", "fail", "The partition table magic, descriptor and entry count must be found; without them nothing else can be checked.", "[C]"),
        ("image-size", "fail", "An image larger than the 16 MiB flash cannot be written; a smaller one is an update package or a trimmed image.", "[C]"),
        ("sum16", "info", "The Dell updater compares the 16-bit byte sum of the chip read-back with the file's.", "[C]"),
        ("descriptor-range", "fail", "The descriptor prefix and image end must lie inside the image and agree with the table position.", "[C]"),
        ("boot-crc32", "fail", "The loader's only boot-time check: CRC-32 over the boot-checked range must match the descriptor, or stage 2 loops forever.", "[C]"),
        ("app-inflate", "fail", "The compressed application must inflate with a matching size field; the loader jumps into it without checking.", "[C]"),
        ("partition-bounds", "fail", "A partition entry that points outside the image or into the application.", "[C]"),
        ("partition-integrity", "fail", "Each partition must inflate (compressed ones), carry its size field, BE EF marker and CRC-16.", "[C]"),
        ("partition-packing", "fail", "Partitions are packed back to back and the trailer position is the end of the last one.", "[C]"),
        ("trailer-crc32", "warn", "CRC-32 over [0, trailer position). The loader ignores it [C]; the application may not [U].", "[C]"),
        ("whole-file-crc32", "warn", "Some files (Dell UP3218K) end with a CRC-32 of everything before it. Who checks it is unknown [U].", "[C]"),
        ("trailer-signature", "info", "A long hex string after the trailer CRC is probably the Dell ECDSA signature; any change invalidates it.", "[I]"),
        ("against", "fail", "With --against: what changed relative to the original (bytes below 0x30000, in 0109, in the boot range or signed range).", "[C]"),
    ]
    for i, sev, why, ev in d:
        register(Rule(i, sev, why, ev))


_builtins()
from mstarfw.image.rules import checksums, regions, glyphs, index  # noqa: E402,F401  (register the extra rules)

DEFAULT_IDS = [r.id for r in REGISTRY.values() if r.default]


def groups() -> dict[str, list[str]]:
    return {"all": list(REGISTRY), "default": DEFAULT_IDS, "extra": [r.id for r in REGISTRY.values() if not r.default and r.group != "index"],
            "index": [r.id for r in REGISTRY.values() if r.group == "index"]}


def _expand(tokens: list[str]) -> list[str]:
    g, out = groups(), []
    for t in tokens:
        t = t.strip()
        if not t:
            continue
        if t in g:
            out += g[t]
        elif t in REGISTRY:
            out.append(t)
        else:
            raise MstarfwError(f"unknown rule {t!r}; `mstarfw check --list-rules` lists the rule ids and groups ({', '.join(g)})")
    return out


def split(value: str | list[str] | None) -> list[str]:
    if value is None:
        return []
    items = [value] if isinstance(value, str) else value
    return [t for v in items for t in v.split(",") if t.strip()]


def resolve(select: str | list[str] | None = None, ignore: str | list[str] | None = None, has_index: bool = False) -> list[Rule]:
    """Rules to run. No `select`: the default rules, plus the index rules when an index was given."""
    sel = split(select)
    ids = _expand(sel) if sel else DEFAULT_IDS + (groups()["index"] if has_index else [])
    drop = set(_expand(split(ignore)))
    seen: list[str] = []
    for i in ids:
        if i not in drop and i not in seen:
            seen.append(i)
    return [REGISTRY[i] for i in REGISTRY if i in seen]


def run(data: bytes, against: bytes | None = None, *, select=None, ignore=None, index: str | None = None,
        index_code_end: int | None = None, index_accepted: frozenset[int] = frozenset()) -> tuple[lint.Report, list[Rule]]:
    """Lint `data` with the selected rules. Returns the (filtered) report and the rules that ran."""
    rules = resolve(select, ignore, index is not None)
    ids = {r.id for r in rules}
    rep = lint.lint(data, against)
    rep.findings = [f for f in rep.findings if rule_of(f.code) in ids]
    ctx = Context(data, rep.layout, index, index_code_end, index_accepted)
    for r in rules:
        if r.check is not None and (r.group != "index" or index is not None):
            rep.findings += r.check(ctx)
    return rep, rules

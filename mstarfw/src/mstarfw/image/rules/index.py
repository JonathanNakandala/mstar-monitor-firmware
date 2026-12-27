"""Index rules (optional, run when `--index FILE` is passed): does a function index agree with the image's application?

A re-implementation of the row checks of the project's index checker, working on any TSV with `address`,
`size` and `name` columns. Address convention: the address is a LABEL = run-time
address - 0x3800, so the file offset in the inflated application is `label - load address` (0x200000 in nearly every image).

  index-format     address not 0x%08x, size not a positive integer, name not an identifier
  index-range      label below the load address of the image, or the extent runs past the end of the code (`--index-code-end`, default the
                   end of the inflated application)
  index-duplicate  one address on two rows
  index-overlap    address + size passes the next row's address; `--index-accepted` lists labels where that is by design
  index-name       a FUN_xxxxxxxx name that does not match its own address; one name on several rows
  index-blank      a row whose bytes in the application are all 0x00 or all 0xFF (the row does not point at code)

Each rule reports at most `LIMIT` rows and then one summary line. Read only.
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path

from mstarfw.codecs import deflate
from mstarfw.core import containers
from mstarfw.core.errors import FormatError, MstarfwError
from mstarfw.image import layout
from mstarfw.image.lint import Finding
from mstarfw.image.rules import Context, Rule, register

LABEL_BASE = containers.LOAD_ADDRESS  # where the image states no other
LIMIT = 40
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_.$]*$")
ADDR = re.compile(r"^0x[0-9a-f]{8}$")
DEFAULT_NAME = re.compile(r"FUN_([0-9a-f]{8})$")


def read_rows(path: str | Path) -> list[dict]:
    try:
        with open(path, newline="", encoding="utf-8") as f:
            rows = []
            for n, r in enumerate(csv.DictReader(f, delimiter="\t"), 2):
                r["_line"] = n
                rows.append(r)
    except OSError as e:
        raise MstarfwError(f"cannot read the index {path}: {e}") from e
    if not rows or not {"address", "size", "name"} <= set(rows[0]):
        raise FormatError(f"{path}: an index needs address, size and name columns")
    return rows


def read_accepted(path: str | Path) -> frozenset[int]:
    """Labels of a TSV with a `label` column (and optionally `action`: only keep/review count)."""
    out = set()
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r.get("action", "keep") in ("keep", "review") and ADDR.match(r.get("label", "")):
                out.add(int(r["label"], 16))
    return frozenset(out)


def analyse(rows: list[dict], app: bytes | None, code_end: int | None, accepted: frozenset[int] = frozenset(),
            base: int = LABEL_BASE) -> list[tuple[str, str, str]]:
    """(rule, severity, message) per problem. `base`: the label of application offset 0."""
    out: list[tuple[str, str, str]] = []
    end = code_end if code_end is not None else (base + len(app) if app is not None else None)
    good: list[tuple[int, int, dict]] = []
    for r in rows:
        where = f"line {r['_line']}"
        if not ADDR.match(r["address"]):
            out.append(("index-format", "fail", f"{where}: address {r['address']!r} is not 0x%08x"))
            continue
        if not (r["size"].isdigit() and int(r["size"]) > 0):
            out.append(("index-format", "fail", f"{where}: size {r['size']!r} is not a positive integer"))
            continue
        if not IDENT.match(r["name"]):
            out.append(("index-format", "fail", f"{where}: name {r['name']!r} is not an identifier"))
        a, s = int(r["address"], 16), int(r["size"])
        if a < base:
            out.append(("index-range", "fail", f"{where}: label {a:#x} is below {base:#x}"))
        elif end is not None and a + s > end:
            out.append(("index-range", "fail", f"{where}: {r['address']} size {s} runs past the end of the code ({end:#x})"))
        m = DEFAULT_NAME.match(r["name"])
        if m and int(m.group(1), 16) != a:
            out.append(("index-name", "warn", f"{where}: {r['name']} does not match its own address {r['address']}"))
        if app is not None and base <= a and a - base + s <= len(app):
            body = app[a - base:a - base + s]
            if body == bytes(s) or body == b"\xff" * s:
                out.append(("index-blank", "warn", f"{where}: {r['address']} ({r['name']}, {s} bytes) is all {'0x00' if body[0] == 0 else '0xff'} in the application"))
        good.append((a, s, r))
    by_addr: dict[int, list[dict]] = defaultdict(list)
    by_name: dict[str, list[dict]] = defaultdict(list)
    for a, _s, r in good:
        by_addr[a].append(r)
        by_name[r["name"]].append(r)
    out += [("index-duplicate", "fail", f"line {rs[1]['_line']}: address {rs[0]['address']} is also on line {rs[0]['_line']}") for rs in by_addr.values() if len(rs) > 1]
    out += [("index-name", "warn", f"name {n} is on {len(rs)} rows: " + ", ".join(x["address"] for x in rs[:6])) for n, rs in by_name.items() if len(rs) > 1]
    good.sort(key=lambda t: t[0])
    for (a, s, r), (b, _s2, nxt) in zip(good, good[1:]):
        if a != b and a + s > b:
            msg = f"line {r['_line']}: {r['address']} size {s} runs {a + s - b} byte(s) into {nxt['address']} ({nxt['name']})"
            out.append(("index-overlap", "info" if a in accepted else "fail", msg + (" (accepted)" if a in accepted else "")))
    return out


def _app(data: bytes) -> tuple[bytes | None, int]:
    """The application (None: it does not unpack), and the label of its first byte."""
    base = LABEL_BASE
    try:
        lay = layout.scan(data)  # the application only: partitions are not opened
        base = containers.app_base(lay.desc) - containers.PREFIX_LENGTH
        return deflate.inflate(data[lay.prefix + containers.PREFIX_LENGTH: lay.desc[3] - 6])[0], base
    except (MstarfwError, ValueError, TypeError, IndexError):
        return None, base


def run(ctx: Context) -> list[Finding]:
    if "index" in ctx.cache:
        return ctx.cache["index"]
    rows = read_rows(ctx.index_path)
    app, base = _app(ctx.data)
    problems = analyse(rows, app, ctx.index_code_end, ctx.index_accepted, base)
    out, count = [], defaultdict(int)
    for rule, sev, msg in problems:
        count[rule] += 1
        if count[rule] <= LIMIT:
            out.append(Finding(sev, rule, msg, "[C]"))
    for rule, n in count.items():
        if n > LIMIT:
            out.append(Finding("info", rule, f"... {n - LIMIT} more {rule} problem(s) not shown", "[C]"))
    ctx.cache["index"] = out
    return out


def _mk(rule_id: str, severity: str, why: str) -> None:
    # One shared analysis, filtered per rule, so --select/--ignore work per rule.
    register(Rule(rule_id, severity, why, "[C]", False, lambda ctx, r=rule_id: [f for f in run(ctx) if f.code == r], "index"))


_mk("index-format", "fail", "An index row whose address, size or name is malformed.")
_mk("index-range", "fail", "An index row outside the application: below the label base or running past the end of the code.")
_mk("index-duplicate", "fail", "Two index rows at the same address.")
_mk("index-overlap", "fail", "An index row whose size runs into the next row (bytes claimed by two functions) unless accepted by design.")
_mk("index-name", "warn", "A default FUN_ name that does not match its address, or one name on several rows.")
_mk("index-blank", "warn", "An index row that points at all-zero or all-0xff bytes: not at code.")

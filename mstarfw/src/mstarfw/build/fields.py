"""The field table: every computed word of an image as a pure function, evaluated in dependency order.

`data/fieldtables/<family>.json` lists the fields: id, location rule, width, endianness, algorithm, input ranges and
the fields each one depends on. Location, input and value expressions are tiny integer expressions (names, + - *)
over the symbols of a `regions.Plan` and, for per-partition fields (`each`), `part_addr`, `part_len`, `part_index`.
`evaluate` returns every field with its stored and computed value; `apply` returns a NEW image with the computed values
written in topological order (an image that already agrees comes back byte-identical); `require_fresh` raises
ChecksumError naming every stale field. Sealed bytes are only ever hashed or CRC-ed in memory, never printed, and no
signature is touched: the trailer text is outside every input range except the CRC the vendor format itself defines.
"""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from importlib import resources

from mstarfw.build import regions as reg
from mstarfw.core import containers, trailer
from mstarfw.core.checksums import crc16_partition, crc32_boot
from mstarfw.core.errors import ChecksumError, FormatError
from mstarfw.image import layout as layout_mod

DEFAULT_FAMILY = "dell-up2718q"
NO_TRAILER = "dell-up3218k"  # no trailer CRC-32, but a CRC-32 of the whole file
ALGORITHMS = ("u32-expr", "crc16-0x8005", "crc32-0x04C11DB7-seed0")


@dataclass(frozen=True)
class Spec:
    id: str
    label: str
    location: str
    width: int
    big: bool
    algorithm: str
    expr: str
    inputs: tuple[tuple[str, str], ...]
    deps: tuple[str, ...]
    each: str  # "", "table" (every entry), "crc16" (compressed, not opaque), "d000"
    tag: str


@dataclass(frozen=True)
class FieldValue:
    id: str  # instance id: the spec id, plus ":<partition id>" for per-partition fields
    spec: str
    label: str
    offset: int
    width: int
    big: bool
    algorithm: str
    inputs: tuple[tuple[int, int], ...]
    deps: tuple[str, ...]  # instance ids
    stored: int
    computed: int
    tag: str

    @property
    def ok(self) -> bool:
        return self.stored == self.computed

    @property
    def span(self) -> tuple[int, int]:
        return self.offset, self.offset + self.width

    def as_dict(self) -> dict:
        h = lambda v: f"{v:0{2 * self.width}x}"  # noqa: E731
        return {"field": self.id, "label": self.label, "offset": self.offset, "width": self.width, "algorithm": self.algorithm,
                "inputs": [list(r) for r in self.inputs], "deps": list(self.deps), "stored": h(self.stored), "computed": h(self.computed),
                "ok": self.ok, "tag": self.tag}


def load_table(family: str = DEFAULT_FAMILY) -> list[Spec]:
    raw = json.loads(resources.files("mstarfw").joinpath(f"data/fieldtables/{family}.json").read_text(encoding="utf-8"))
    if raw.get("schema") != "mstarfw.fieldtable/1":
        raise FormatError(f"field table {family}: unknown schema {raw.get('schema')!r}")
    specs = [Spec(f["id"], f["label"], f["location"], f["width"], f["endian"] == "be", f["algorithm"], f.get("expr", ""),
                  tuple((a, b) for a, b in f.get("inputs", [])), tuple(f.get("deps", [])), f.get("each", ""), f["tag"]) for f in raw["fields"]]
    for s in specs:
        if s.algorithm not in ALGORITHMS:
            raise FormatError(f"field {s.id}: unknown algorithm {s.algorithm}")
    return specs


def table_of(data: bytes) -> str:
    """The field table for the layout of an image."""
    lay = layout_mod.scan(data)
    if lay.trailer_at is None or not trailer.unused(data, lay.trailer_at):
        return DEFAULT_FAMILY
    return NO_TRAILER if trailer.whole_file(data, lay.trailer_at, lay.quirks) is not None else DEFAULT_FAMILY


def _eval(expr: str, sym: dict[str, int]) -> int:
    """Integer expressions only: names from `sym`, integer literals, + - *, unary minus, parentheses."""
    def go(n: ast.AST) -> int:
        if isinstance(n, ast.Expression):
            return go(n.body)
        if isinstance(n, ast.Constant) and type(n.value) is int:
            return n.value
        if isinstance(n, ast.Name) and n.id in sym:
            return sym[n.id]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -go(n.operand)
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult)):
            a, b = go(n.left), go(n.right)
            return a + b if isinstance(n.op, ast.Add) else a - b if isinstance(n.op, ast.Sub) else a * b
        raise FormatError(f"field expression {expr!r}: unsupported element {type(n).__name__}")
    return go(ast.parse(expr, mode="eval"))


def _selected(each: str, entries: tuple[reg.PlanEntry, ...]) -> list[reg.PlanEntry]:
    if each == "table":
        return list(entries)
    if each == "crc16":
        return [e for e in entries if e.compressed and e.ident not in containers.OPAQUE_IDS]
    if each == "d000":
        return [e for e in entries if e.ident == reg.D000]
    raise FormatError(f"unknown each rule {each!r}")


def _instances(specs: list[Spec], plan: reg.Plan) -> list[tuple[Spec, str, dict[str, int]]]:
    base = plan.symbols()
    out = []
    for s in specs:
        if not s.each:
            out.append((s, s.id, base))
        else:
            for e in _selected(s.each, plan.entries):
                out.append((s, f"{s.id}:{e.ident:04x}", {**base, "part_addr": e.address, "part_len": e.length, "part_index": e.index}))
    return out


def _resolve_deps(inst: list[tuple[Spec, str, dict[str, int]]]) -> dict[str, tuple[str, ...]]:
    ids = [i for _, i, _ in inst]
    out = {}
    for s, iid, _ in inst:
        want = [d for dep in s.deps for d in ids if d == dep or d.startswith(dep + ":")] if s.deps != ("*",) else [d for d in ids if d != iid]
        out[iid] = tuple(want)
    return out


def _topo(inst, deps: dict[str, tuple[str, ...]]) -> list:
    done, order, left = set(), [], list(inst)
    while left:
        ready = [x for x in left if all(d in done for d in deps[x[1]])]
        if not ready:
            raise FormatError("field table has a dependency cycle: " + ", ".join(x[1] for x in left))
        x = ready[0]
        order.append(x)
        done.add(x[1])
        left.remove(x)
    return order


def _compute(s: Spec, sym: dict[str, int], buf: bytes | bytearray) -> tuple[int, tuple[tuple[int, int], ...]]:
    ranges = tuple((_eval(a, sym), _eval(b, sym)) for a, b in s.inputs)
    if s.algorithm == "u32-expr":
        return _eval(s.expr, sym) & 0xFFFFFFFF, ranges
    blob = b"".join(bytes(buf[a:b]) for a, b in ranges)
    return (crc16_partition(blob) if s.algorithm == "crc16-0x8005" else crc32_boot(blob)), ranges


def _run(data: bytes, plan: reg.Plan, specs: list[Spec], write: bool) -> tuple[list[FieldValue], bytes]:
    inst = _instances(specs, plan)
    deps = _resolve_deps(inst)
    buf = bytearray(data)
    out = []
    for s, iid, sym in _topo(inst, deps):
        off = _eval(s.location, sym)
        if not (0 <= off and off + s.width <= len(buf)):
            raise FormatError(f"field {iid}: location {off:#x} is outside the image")
        stored = int.from_bytes(buf[off:off + s.width], "big" if s.big else "little")
        value, ranges = _compute(s, sym, buf)
        out.append(FieldValue(iid, s.id, s.label, off, s.width, s.big, s.algorithm, ranges, deps[iid], stored, value, s.tag))
        if write:
            buf[off:off + s.width] = value.to_bytes(s.width, "big" if s.big else "little")
    return out, bytes(buf)


def evaluate(data: bytes, specs: list[Spec] | None = None, plan: reg.Plan | None = None) -> list[FieldValue]:
    """Every field in evaluation order, each against the image as stored (a stale upstream value is judged on its own)."""
    return _run(data, plan or reg.plan_of(data), specs or load_table(table_of(data)), False)[0]


def apply(data: bytes, specs: list[Spec] | None = None, plan: reg.Plan | None = None) -> bytes:
    """A new image with every computed field written, in dependency order. Never touches a byte outside the fields."""
    return _run(data, plan or reg.plan_of(data), specs or load_table(table_of(data)), True)[1]


def stale(data: bytes, specs: list[Spec] | None = None, plan: reg.Plan | None = None) -> list[FieldValue]:
    return [f for f in evaluate(data, specs, plan) if not f.ok]


def require_fresh(data: bytes, specs: list[Spec] | None = None, plan: reg.Plan | None = None) -> None:
    bad = stale(data, specs, plan)
    if bad:
        raise ChecksumError("; ".join(f"{f.id} at {f.offset:#x}: stored {f.stored:#x}, computed {f.computed:#x}" for f in bad))


def validate_table(values: list[FieldValue]) -> list[str]:
    """Dependency completeness: a field whose stored word lies inside another field's input range must be among that
    field's (transitive) dependencies. Returns the violations (empty when the table is sound)."""
    by_id = {v.id: v for v in values}

    def closure(v: FieldValue) -> set[str]:
        seen: set[str] = set()
        todo = list(v.deps)
        while todo:
            d = todo.pop()
            if d not in seen:
                seen.add(d)
                todo += by_id[d].deps
        return seen

    bad = []
    for f in values:
        need = closure(f)
        for g in values:
            if g.id != f.id and g.id not in need and any(g.offset < b and a < g.offset + g.width for a, b in f.inputs):
                bad.append(f"{f.id} reads {g.id} at {g.offset:#x} but does not depend on it")
    return bad

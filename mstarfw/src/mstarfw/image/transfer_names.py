"""Name proposals from a cross-firmware match: which names of the source index could apply to the target.

Never merges anything. `propose()` turns the matches of `mstarfw.image.transfer` (or, without listings, of the byte-window
vote of `mstarfw.matrix.functions`) into rows with a match score, a confidence class, the evidence tag [I] (a name carried
over by structural similarity is an inference, not a reading of the target) and a collision check. The caller writes the
rows to a NEW TSV for a person to review.

Collision checks (a row with any of them is `collision`, not `proposed`):
  target-overlap   two source functions map onto overlapping target ranges (one of them is wrong)
  name-reused      the same name is proposed for several target addresses
  target-name      with a target index: the target address already carries a different, non-default name
  name-in-target   with a target index: the proposed name already exists at another target address
A row below the thresholds is `below-threshold` (not written unless asked). With a target index, a row whose target address
already has exactly this name is `agrees`.

Shingle matcher (`--method shingle`): `match_shingles` fingerprints each source function with `image.shingle`
(opcode-skeleton shingles, so a relocated operand or a moved function does not matter) and finds it in the target by a
shingle vote over the target's skeleton, verified with the Jaccard `shingle.score`. Confidence is graded from the score, the
margin over the runner-up candidate, the function length and the prologue shape (`addi r1,-N` then `sw M(r1),r9`).
`propose_shingle` puts every row that is not high or medium confidence, and every collision, in the review table; nothing is
applied automatically (nothing in this module writes any index or image). Names carried are only the source index's own names;
vendor spellings appear only in the optional alias columns.
"""

from __future__ import annotations

import bisect
import csv
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from mstarfw.core.errors import FormatError, MstarfwError
from mstarfw.image import matchcore, shingle
from mstarfw.image.transfer import CONFIDENCE_ORDER, LABEL_SHIFT, Func, Listing, Match, transfer_matches

DEFAULT_NAME = re.compile(r"(FUN|LAB|DAT)_[0-9a-fA-F]{6,8}$")
SKIP_SUBSYSTEMS = frozenset({"hdcp", "hdcp_hdmi"})  # content protection: not compared
COLUMNS = ["target_label", "name", "subsystem", "source_label", "source_size", "score", "votes", "unique", "method", "confidence",
           "evidence", "status", "collisions", "note"]
LABEL_BASE = 0x200000


def read_index(path: str | Path, stage: int | None = None) -> list[dict]:
    """The function index TSV (address, size, name[, subsystem]). The stage 1/2 table of the bootloader work
    (stage, flash_addr, size, name, confidence, ...) is also accepted: its `flash_addr` becomes the label
    `LABEL_BASE + flash_addr` (so a raw stage image read from byte 0 lines up), `stage` filters one stage, and the C/I
    evidence letter is kept as `evidence`."""
    try:
        with open(path, newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f, delimiter="\t")]
    except OSError as e:
        raise MstarfwError(f"cannot read the index {path}: {e}") from e
    if rows and {"flash_addr", "size", "name", "stage"} <= set(rows[0]):
        out = []
        for r in rows:
            if stage is not None and r["stage"] != str(stage):
                continue
            try:
                out.append({"label": LABEL_BASE + int(r["flash_addr"], 16), "size": int(r["size"]), "name": r["name"],
                            "subsystem": f"stage{r['stage']}", "evidence": r.get("confidence", "")})
            except ValueError:
                continue
        return out
    if not rows or not {"address", "size", "name"} <= set(rows[0]):
        raise FormatError(f"{path}: an index needs address, size and name columns")
    out = []
    for r in rows:
        try:
            out.append({"label": int(r["address"], 16), "size": int(r["size"]), "name": r["name"], "subsystem": r.get("subsystem", "")})
        except ValueError:
            continue
    return out


def is_default_name(name: str) -> bool:
    return bool(DEFAULT_NAME.match(name))


def comparable(rows: list[dict]) -> list[Func]:
    """The functions the matcher compares: no content protection, no thunks."""
    return [Func(r["label"], r["size"], r["name"], r["subsystem"]) for r in rows
            if r["subsystem"] not in SKIP_SUBSYSTEMS and not r["name"].startswith("thunk_")]


def match_listings(src: Listing, rows: list[dict], other: Listing, min_cov: float = 0.25) -> dict[int, Match]:
    return transfer_matches(src, comparable(rows), other, min_cov)


def match_bytes(src_app: bytes, rows: list[dict], other_app: bytes, *, base: int = LABEL_BASE, other_base: int | None = None) -> dict[int, Match]:
    """Fallback without listings: the byte-window vote of `mstarfw.matrix.functions` (needs numpy; fewer matches than the
    instruction matcher because a window holding a relocated word does not vote).
    `base`, `other_base`: the label of offset 0 in each application (`other_base` None: the same)."""
    other_base = base if other_base is None else other_base
    from mstarfw.matrix import functions as mf

    fns = [r for r in rows if r["subsystem"] not in SKIP_SUBSYSTEMS and not r["name"].startswith("thunk_") and r["size"] >= 24]
    by_off = {r["label"] - base: r for r in fns}
    rs = mf.match_functions(src_app, [{"offset": o, "size": r["size"], "name": r["name"], "subsystem": r["subsystem"]} for o, r in by_off.items()],
                            other_app)
    res: dict[int, Match] = {}
    for r in rs:
        if r["matched"]:
            label = r["offset"] + base
            start = r["other_offset"] + other_base + LABEL_SHIFT  # run-time address, so Match.other_label is the label
            res[label] = Match(label, start, 0, 0, r["size"], r["size"], r["similarity"], r["votes"], 0, True, "bytes")
    return res


@dataclass
class Row:
    match: Match
    func: Func
    status: str = "proposed"
    collisions: list[str] = field(default_factory=list)
    note: str = ""

    def as_list(self) -> list:
        m = self.match
        return [f"0x{m.other_label:08x}", self.func.name, self.func.subsystem, f"0x{self.func.label:08x}", self.func.size, m.coverage,
                m.votes, int(m.unique), m.method, m.confidence, "[I]", self.status, ";".join(self.collisions), self.note]


def propose(rows: list[dict], matches: dict[int, Match], *, min_score: float = 0.6, min_confidence: str = "medium",
            include_default_names: bool = False, target_index: list[dict] | None = None) -> list[Row]:
    """One Row per matched source function with a transferable name, ordered by target address."""
    funcs = {f.label: f for f in comparable(rows)}
    floor = CONFIDENCE_ORDER[min_confidence]
    out: list[Row] = []
    for label, m in sorted(matches.items(), key=lambda kv: kv[1].other_start):
        f = funcs.get(label)
        if f is None or (not include_default_names and is_default_name(f.name)):
            continue
        row = Row(m, f)
        if m.coverage < min_score or CONFIDENCE_ORDER[m.confidence] < floor:
            row.status, row.note = "below-threshold", f"score {m.coverage} / confidence {m.confidence} under the thresholds"
        out.append(row)
    _collisions(out, target_index)
    return out


def _collisions(rows: list[Row], target_index: list[dict] | None) -> None:
    live = [r for r in rows if r.status != "below-threshold"]
    # extents: the matcher's measured counterpart extent; the source size for the byte-window fallback
    spans = sorted((r.match.other_label, r.match.other_label + r.match.extent(r.func.size), i) for i, r in enumerate(live))
    reach = None  # (end, index) of the span reaching furthest so far
    for s2, e2, j in spans:
        if reach is not None and s2 < reach[0]:
            live[j].collisions.append(f"target-overlap:{live[reach[1]].func.name}")
            live[reach[1]].collisions.append(f"target-overlap:{live[j].func.name}")
        if reach is None or e2 > reach[0]:
            reach = (e2, j)
    by_name: dict[str, list[Row]] = defaultdict(list)
    for r in live:
        by_name[r.func.name].append(r)
    for name, rs in by_name.items():
        if len({r.match.other_label for r in rs}) > 1:
            for r in rs:
                r.collisions.append("name-reused:" + ",".join(f"0x{x.match.other_label:08x}" for x in rs if x is not r))
    if target_index is not None:
        at = {t["label"]: t["name"] for t in target_index}
        names: dict[str, list[int]] = defaultdict(list)
        for t in target_index:
            names[t["name"]].append(t["label"])
        for r in live:
            have = at.get(r.match.other_label)
            if have == r.func.name:
                r.status, r.note = "agrees", "the target index already has this name here"
            elif have is not None and not is_default_name(have):
                r.collisions.append(f"target-name:{have}")
            elsewhere = [a for a in names.get(r.func.name, []) if a != r.match.other_label]
            if elsewhere:
                r.collisions.append(f"name-in-target:0x{elsewhere[0]:08x}")
    for r in live:
        if r.collisions and r.status == "proposed":
            r.status = "collision"


def write_tsv(rows: list[Row], path: str | Path, include_rejected: bool = False, aliases=None) -> int:
    """Write the proposal TSV to a NEW file (never overwritten). Returns the rows written. With `aliases` (image.aliases.Aliases)
    two columns are appended, `alias` and `alias_pointer`; our name stays in `name`."""
    p = Path(path)
    if p.exists():
        raise MstarfwError(f"{p} exists; never overwritten")
    keep = [r for r in rows if include_rejected or r.status != "below-threshold"]
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(COLUMNS + (["alias", "alias_pointer"] if aliases is not None else []))
        w.writerows(r.as_list() + ([aliases.text(r.func.name), aliases.pointer(r.func.name)] if aliases is not None else []) for r in keep)
    return len(keep)


def summary(rows: list[Row], matches: dict[int, Match], n_functions: int) -> dict:
    status: dict[str, int] = defaultdict(int)
    conf: dict[str, int] = defaultdict(int)
    for r in rows:
        status[r.status] += 1
        conf[r.match.confidence] += 1
    return {"functions_compared": n_functions, "matched": len(matches), "proposal_rows": len(rows), "by_status": dict(sorted(status.items())),
            "by_confidence": dict(sorted(conf.items()))}


# ---- shingle matcher ----------------------------------------------------------------------------------------

MIN_INSTR = 8  # a function shorter than this (in instructions) is too small to fingerprint reliably
MAX_WINDOW = 160  # only the first this-many instructions of a function are fingerprinted
COMMON = 200  # a shingle seen at more than this many target positions carries no information and does not vote
CANDIDATES = 6  # diagonals verified per function
HIGH_SCORE, HIGH_MARGIN = 0.9, 0.2
MEDIUM_SCORE, MEDIUM_MARGIN = 0.75, 0.1


def has_prologue(data: bytes, off: int) -> bool:
    """True when the instruction at `off` and the next one are the usual function prologue: `addi r1,r1,-N` (bt 16-bit,
    bn 24-bit or bg 32-bit form) then `sw M(r1),r9` (24- or 32-bit). The bit patterns are those of the fork's
    `aeon_BE_patterns.xml`; a leaf function has no prologue and simply does not match."""
    d = data[off:off + 8]
    if len(d) < 6:
        return False
    if d[0] == 0x9C and d[1] & 0xF3 == 0x30:
        n = 2
    elif d[0] == 0x1C and d[1] == 0x21 and d[2] & 0x83 == 0x80:
        n = 3
    elif d[0] == 0xFC and d[1] == 0x21 and d[2] & 0xF0 == 0xF0 and d[3] & 3 == 0:
        n = 4
    else:
        return False
    s = d[n:n + 4]
    if len(s) < 4 or s[1] != 0x21:
        return False
    return (s[0] == 0x0D and s[2] & 0x83 == 0) or (s[0] == 0xED and s[2] & 0xF0 == 0 and s[3] & 3 == 0)


@dataclass
class ShingleMatch(Match):
    margin: float = 0.0  # best score minus the runner-up candidate's (the best score itself when there is no runner-up)
    src_prologue: bool = False
    dst_prologue: bool = False

    @property
    def confidence(self) -> str:  # type: ignore[override]
        return shingle_confidence(self)


def shingle_confidence(m: ShingleMatch) -> str:
    c, n = m.coverage, m.n_src
    shape_ok = m.dst_prologue or not m.src_prologue  # a source prologue that the target start lacks is a warning sign
    if c >= HIGH_SCORE and m.margin >= HIGH_MARGIN and n >= 12 and shape_ok:
        return "high"
    if c >= MEDIUM_SCORE and m.margin >= MEDIUM_MARGIN and n >= 12:
        return "medium"
    return "low"


class _Skeleton:
    """A buffer's instruction boundaries and opcode skeleton, walked once from byte 0, plus a shingle position index."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.bounds, self.skel = shingle.skeleton_from(data, 0, len(data))
        self._pos: dict[bytes, list[int]] | None = None

    @property
    def pos(self) -> dict[bytes, list[int]]:
        if self._pos is None:
            k, sk, pos = shingle.SHINGLE_K, self.skel, defaultdict(list)
            for i in range(len(sk) - k + 1):
                pos[sk[i:i + k]].append(i)
            self._pos = pos
        return self._pos

    def index_of(self, off: int) -> int | None:
        i = bisect.bisect_left(self.bounds, off)
        return i if i < len(self.bounds) and self.bounds[i] == off else None


def _match_shingles_native(core, src: bytes, rows: list[dict], dst: bytes, base: int, other_base: int) -> dict[int, ShingleMatch]:
    """`match_shingles` on the Rust crate `mstar-match`: the same matches in the same order; rounding stays here."""
    funcs = [(f.label, f.label - base, min(max(f.size, 0), len(src))) for f in comparable(rows)]
    funcs = [t for t in funcs if 0 <= t[1] < len(src)]
    params = (shingle.SHINGLE_K, MIN_INSTR, MAX_WINDOW, COMMON, CANDIDATES)
    res: dict[int, ShingleMatch] = {}
    for n, d, w, start, end, score, votes, rival, src_pro, dst_pro in core.shingle_match(
            src, dst, [(off, size) for _, off, size in funcs], shingle.OPCODE_MASK, params):
        label = funcs[n][0]
        rival_score, rival_votes = rival if rival else (0.0, 0)
        res[label] = ShingleMatch(label, start + other_base + LABEL_SHIFT, d, d + w, w, w, round(score, 3), votes, rival_votes,
                                  rival is None or score - rival_score >= MEDIUM_MARGIN, "shingle", other_end=end + other_base + LABEL_SHIFT,
                                  margin=round(score - rival_score, 3), src_prologue=src_pro, dst_prologue=dst_pro)
    return res


def match_shingles(src: bytes, rows: list[dict], dst: bytes, *, base: int = LABEL_BASE,
                   other_base: int | None = None) -> dict[int, ShingleMatch]:
    """Shingle-vote match of every comparable source function (offset = label - `base` in `src`) against `dst`, whose own label
    of offset 0 is `other_base` (None: the same)."""
    other_base = base if other_base is None else other_base
    core = matchcore.native()
    if core is not None and isinstance(src, bytes) and isinstance(dst, bytes) and 1 <= shingle.SHINGLE_K <= 4:
        return _match_shingles_native(core, src, rows, dst, base, other_base)
    a, b = _Skeleton(src), _Skeleton(dst)
    k = shingle.SHINGLE_K
    res: dict[int, ShingleMatch] = {}
    for f in comparable(rows):
        off = f.label - base
        i = a.index_of(off) if 0 <= off < len(src) else None
        if i is None:
            continue
        j = bisect.bisect_left(a.bounds, off + f.size)
        w = min(j - i, MAX_WINDOW)
        if w < MIN_INSTR:
            continue
        fp = a.skel[i:i + w]
        votes: Counter[int] = Counter()
        for q in range(w - k + 1):
            hits = b.pos.get(fp[q:q + k])
            if hits and len(hits) <= COMMON:
                votes.update(p - q for p in hits)
        scored: list[tuple[float, bool, int, int]] = []
        for d, v in votes.most_common(CANDIDATES):
            if v < 2 or d < 0 or d + w > len(b.skel):
                continue
            boff = b.bounds[d]
            scored.append((shingle.score(fp, b.skel[d:d + w]), has_prologue(dst, boff), -d, v))
        if not scored:
            continue
        scored.sort(key=lambda t: (-t[0], not (t[1] or not has_prologue(src, off)), -t[2]))
        best = scored[0]
        d = -best[2]
        rival = next((t for t in scored[1:] if abs(-t[2] - d) > 4), None)
        start = b.bounds[d]
        end = b.bounds[d + w] if d + w < len(b.bounds) else len(dst)
        res[f.label] = ShingleMatch(f.label, start + other_base + LABEL_SHIFT, d, d + w, w, w, round(best[0], 3), best[3], rival[3] if rival else 0,
                                    rival is None or best[0] - rival[0] >= MEDIUM_MARGIN, "shingle", other_end=end + other_base + LABEL_SHIFT,
                                    margin=round(best[0] - (rival[0] if rival else 0.0), 3), src_prologue=has_prologue(src, off),
                                    dst_prologue=best[1])
    return res


def propose_shingle(rows: list[dict], matches: dict[int, ShingleMatch], *, min_score: float = 0.6, min_confidence: str = "medium",
                    include_default_names: bool = False, target_index: list[dict] | None = None) -> list[Row]:
    """Like `propose`, but a row under the confidence floor goes to the review table (status `review`) instead of being
    dropped; only a score under `min_score` is `below-threshold`. A collision is also reviewed. Nothing is auto-applied."""
    out = propose(rows, matches, min_score=min_score, min_confidence="low", include_default_names=include_default_names,
                  target_index=target_index)
    floor = CONFIDENCE_ORDER[min_confidence]
    for r in out:
        m = r.match
        if r.status == "proposed" and CONFIDENCE_ORDER[m.confidence] < floor:
            r.status, r.note = "review", f"confidence {m.confidence} under {min_confidence}: needs a person"
        if isinstance(m, ShingleMatch) and r.status != "below-threshold":
            bits = [f"margin {m.margin}"]
            if m.src_prologue:
                bits.append("target start has the prologue" if m.dst_prologue else "target start lacks the source's prologue")
            r.note = "; ".join(filter(None, [r.note, ", ".join(bits)]))
    return out


def review_rows(rows: list[Row]) -> list[Row]:
    """The review table: every row a person must look at (low confidence, or a collision)."""
    return [r for r in rows if r.status in ("review", "collision")]

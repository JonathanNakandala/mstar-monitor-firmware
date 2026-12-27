"""Declarative patch files: TOML in, a validated `PatchFile` out. No image is touched here.

A patch file (see `mstarfw/patches/template.toml.example`):

    name = "osd-plus-sign"
    reason = "why"                         # required
    evidence = "[C]"                       # [C] confirmed, [I] inferred, [U] unknown; required, per edit too (optional there)
    requires = ["a loader module"]         # optional: things the edits need that this file does not carry
    [applies-to]
    family = "MST9U4"                      # required: the SoC string in the boot area
    family-id = "..."                      # optional: the library family id; rebase refuses another family id
    fw-version = "..."                     # optional: the "FW/" string in the application
    image-sha256 = ["..."]                 # optional: whole input image(s) the patch was made for
    [applies-to.target-crc32]              # optional: CRC-32 (zlib) of a decoded target before the patch
    app = "c927621c"
    [[edit]]
    target = "app"                         # "app" (the inflated application) or a partition id ("0820")
    offset = 435344                        # offset in the decoded target, or:
    address = 0x26dc90                     # run-time address (app only; address = offset + 0x203800 [C]; refused for an image that loads elsewhere)
    old = "9c34..."                        # hex of the bytes that must be there (required)
    new = "e458..."                        # hex of the replacement, same length (required)
    evidence = "[C]"; note = "..."
    anchor_sha256_16 = "0123456789abcdef"  # optional long-anchor form (policy: at most 32 literal bytes of vendor data in a committed
    anchor_len = 38                        #   recipe): the first 16 hex characters of the sha256 of the `anchor_len` bytes that start
    anchor_before = 20                     #   `anchor_before` bytes before the edit; checked against the image before the edit is made
    anchor = "4:9c34..."                   # optional: a shingle fingerprint (image/shingle.py),
                                            # "point:skeleton-hex", from `mstarfw patch anchor`; lets check/apply
                                            # relocate the edit when the stored offset no longer holds `old`

Edits to the boot and power-management area, the trailer or signature, and the opaque partitions (0109, 0817, 0827,
d000) cannot even be expressed: they are refused when the file is read.
"""

from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

from mstarfw.core import containers
from mstarfw.core.errors import FormatError, RefusedError
from mstarfw.image import shingle

APP_BASE = containers.DEFAULT_APP_BASE  # run-time address of inflated-application byte 0: 0x200000 + 0x3800 [C: matches all 11 hook/table sites of the OSD row bundle]
OPAQUE = {0x109: "Secure R2", 0x817: "HDCP key material", 0x827: "HDCP key material", 0xD000: "end marker"}
FORBIDDEN_TARGETS = {"boot": "the boot and power-management area", "pm": "the power-management code", "trailer": "the trailer CRC-32",
                     "signature": "the signature"}
EVIDENCE = ("[C]", "[I]", "[U]")
TOP_KEYS = {"name", "description", "reason", "evidence", "requires", "applies-to", "edit", "approval"}
APPLIES_KEYS = {"family", "family-id", "fw-version", "image-sha256", "target-crc32"}
EDIT_KEYS = {"target", "offset", "address", "old", "new", "evidence", "note", "anchor", "anchor_sha256_16", "anchor_len", "anchor_before"}
MAX_LITERAL_ANCHOR = 32  # bytes of vendor data allowed as a literal in a committed recipe; longer: hash form


@dataclass(frozen=True)
class Edit:
    target: str  # "app" or four hex digits
    offset: int
    old: bytes
    new: bytes
    evidence: str = ""
    note: str = ""
    anchor: str = ""  # optional hex shingle fingerprint (image/shingle.py); "" if the edit has none
    anchor_sha256_16: str = ""  # optional context window by hash (see the module docstring); "" if none
    anchor_len: int = 0
    anchor_before: int = 0  # bytes of the window that lie before the edit's offset
    by_address: bool = field(default=False, compare=False)  # the file gives a run-time address, turned into `offset` with APP_BASE

    @property
    def length(self) -> int:
        return len(self.new)

    def anchor_holds(self, content: bytes, at: int | None = None) -> bool:
        """True when the edit has no anchor window, or the window around offset `at` (default the stored offset) hashes to the recorded value."""
        if not self.anchor_sha256_16:
            return True
        start = (self.offset if at is None else at) - self.anchor_before
        if start < 0 or start + self.anchor_len > len(content):
            return False
        return hashlib.sha256(bytes(content[start:start + self.anchor_len])).hexdigest()[:16] == self.anchor_sha256_16

    @property
    def ident(self) -> int | None:
        return None if self.target == "app" else int(self.target, 16)


@dataclass(frozen=True)
class PatchFile:
    name: str
    reason: str
    evidence: str
    family: str
    edits: tuple[Edit, ...]
    description: str = ""
    fw_version: str | None = None
    image_sha256: tuple[str, ...] = ()
    target_crc32: tuple[tuple[str, int], ...] = ()
    requires: tuple[str, ...] = ()
    path: str = ""
    reverse: bool = False  # True for the inverse (old and new swapped)
    family_id: str = ""  # optional library family id (`family_id`); `family` stays the SoC string. `image_sha256` is the list of supported bases
    approvals: tuple[tuple[str, str], ...] = ()  # ((catalogue row id, approval id OX8-...), ...) for dangerous domains; never unlocks hdcp

    def inverse(self) -> PatchFile:
        """The revert patch: every edit with old and new swapped (and in reverse order). The base-image identity checks
        and the anchor windows (hashes of the unpatched bytes) do not apply to the patched image, so they are dropped; the old-bytes guard is what protects a revert."""
        edits = tuple(replace(e, old=e.new, new=e.old, anchor_sha256_16="", anchor_len=0, anchor_before=0) for e in reversed(self.edits))
        return replace(self, edits=edits, image_sha256=(), target_crc32=(), reverse=not self.reverse)


def _hex(v, where: str) -> bytes:
    if not isinstance(v, str):
        raise FormatError(f"{where}: expected a hex string")
    try:
        b = bytes.fromhex(v.replace(" ", ""))
    except ValueError:
        raise FormatError(f"{where}: not hex") from None
    if not b:
        raise FormatError(f"{where}: empty")
    return b


def _int(v, where: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise FormatError(f"{where}: expected a non-negative integer")
    return v


def _target(raw, where: str) -> str:
    t = str(raw).strip().lower()
    if t in FORBIDDEN_TARGETS:
        raise RefusedError(f"{where}: {FORBIDDEN_TARGETS[t]} is never edited by a patch")
    if t == "app":
        return t
    t = t.removeprefix("partition:").removeprefix("0x")
    try:
        ident = int(t, 16)
    except ValueError:
        raise FormatError(f"{where}: target must be 'app' or a partition id, not {raw!r}") from None
    if ident in OPAQUE:
        raise RefusedError(f"{where}: partition {ident:04x} is opaque ({OPAQUE[ident]}) and is never edited by a patch")
    if not 0 <= ident <= 0xFFFF:
        raise FormatError(f"{where}: bad partition id")
    return f"{ident:04x}"


def _anchor_window(d: dict, where: str) -> tuple[str, int, int]:
    """The optional `anchor_sha256_16` / `anchor_len` / `anchor_before` triple: all or none; the hash is 16 hex characters."""
    keys = [k for k in ("anchor_sha256_16", "anchor_len") if k in d]
    if "anchor_before" in d and not keys:
        raise FormatError(f"{where}: anchor_before needs anchor_sha256_16 and anchor_len")
    if not keys:
        return "", 0, 0
    if len(keys) != 2:
        raise FormatError(f"{where}: anchor_sha256_16 and anchor_len go together")
    h = d["anchor_sha256_16"]
    if not isinstance(h, str) or len(h) != 16 or any(c not in "0123456789abcdef" for c in h):
        raise FormatError(f"{where} anchor_sha256_16: 16 lowercase hex characters")
    n = _int(d["anchor_len"], f"{where} anchor_len")
    if n < 1:
        raise FormatError(f"{where} anchor_len: at least 1")
    return h, n, _int(d.get("anchor_before", 0), f"{where} anchor_before")


def _edit(d: dict, i: int) -> Edit:
    where = f"edit {i}"
    extra = set(d) - EDIT_KEYS
    if extra:
        raise FormatError(f"{where}: unknown key(s) {sorted(extra)}")
    for k in ("target", "old", "new"):
        if k not in d:
            raise FormatError(f"{where}: missing '{k}'")
    target = _target(d["target"], where)
    if ("offset" in d) == ("address" in d):
        raise FormatError(f"{where}: give exactly one of 'offset' and 'address'")
    if "address" in d:
        if target != "app":
            raise FormatError(f"{where}: 'address' (a run-time address) only exists for the application; use 'offset'")
        addr = _int(d["address"], f"{where} address")
        if addr < APP_BASE:
            raise RefusedError(f"{where}: address {addr:#x} is below the application ({APP_BASE:#x}): boot and power-management area, never edited")
        offset = addr - APP_BASE
    else:
        offset = _int(d["offset"], f"{where} offset")
    old, new = _hex(d["old"], f"{where} old"), _hex(d["new"], f"{where} new")
    if len(old) != len(new):
        raise FormatError(f"{where}: old and new must have the same length ({len(old)} vs {len(new)})")
    ev = str(d.get("evidence", ""))
    if ev and ev not in EVIDENCE:
        raise FormatError(f"{where}: evidence must be one of {EVIDENCE}")
    anchor = str(d.get("anchor", ""))
    if anchor and anchor.startswith("win:"):
        from mstarfw.image import anchor as anchor_mod  # window-hash kind; anchor.py imports this module, so import late
        try:
            anchor_mod.parse_window(anchor)
        except ValueError:
            raise FormatError(f"{where} anchor: not a window anchor ('win:<before>:<after>:<16 hex>')") from None
    elif anchor:
        try:
            shingle.Fingerprint.from_hex(anchor)
        except ValueError:
            raise FormatError(f"{where} anchor: not a shingle fingerprint ('point:skeleton-hex', or plain hex) or a window anchor ('win:B:A:hash16')") from None
    a16, alen, abefore = _anchor_window(d, where)
    return Edit(target, offset, old, new, ev, str(d.get("note", "")), anchor, a16, alen, abefore, "address" in d)


def parse(text: str, path: str = "") -> PatchFile:
    try:
        d = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise FormatError(f"{path or 'patch'}: not valid TOML: {e}") from None
    extra = set(d) - TOP_KEYS
    if extra:
        raise FormatError(f"unknown top-level key(s) {sorted(extra)}")
    for k in ("name", "reason", "evidence"):
        if not isinstance(d.get(k), str) or not d[k]:
            raise FormatError(f"missing '{k}'")
    if d["evidence"] not in EVIDENCE:
        raise FormatError(f"evidence must be one of {EVIDENCE}")
    ap = d.get("applies-to")
    if not isinstance(ap, dict) or not isinstance(ap.get("family"), str):
        raise FormatError("[applies-to] with a 'family' is required")
    extra = set(ap) - APPLIES_KEYS
    if extra:
        raise FormatError(f"[applies-to]: unknown key(s) {sorted(extra)}")
    shas = ap.get("image-sha256", [])
    shas = [shas] if isinstance(shas, str) else list(shas)
    fid = ap.get("family-id", "")
    if not isinstance(fid, str):
        raise FormatError("[applies-to] family-id: a string")
    if any(not isinstance(s, str) or len(s) != 64 for s in shas):
        raise FormatError("[applies-to] image-sha256: 64-hex-digit strings")
    crcs = tuple(sorted((_target(k, "target-crc32"), int(str(v), 16)) for k, v in (ap.get("target-crc32") or {}).items()))
    edits = tuple(_edit(e, i + 1) for i, e in enumerate(d.get("edit", [])))
    approvals = []
    for i, a in enumerate(d.get("approval", [])):
        if not isinstance(a, dict) or set(a) != {"row", "id"} or not all(isinstance(v, str) for v in a.values()):
            raise FormatError(f"approval {i + 1}: expected [[approval]] with row (catalogue row id) and id (approval id OX8-...)")
        approvals.append((a["row"], a["id"]))
    if not edits:
        raise FormatError("no [[edit]] entries")
    return PatchFile(d["name"], d["reason"], d["evidence"], ap["family"], edits, str(d.get("description", "")), ap.get("fw-version"),
                     tuple(s.lower() for s in shas), crcs, tuple(map(str, d.get("requires", []))), path,
                     family_id=fid, approvals=tuple(approvals))


def address_problem(pf: PatchFile, desc: tuple[int, ...] | None) -> str | None:
    """Why the run-time addresses in `pf`, which are read with APP_BASE, cannot be used for an image with these descriptor words."""
    base = containers.app_base(desc)
    n = [i for i, e in enumerate(pf.edits, 1) if e.by_address]
    if not n or base == APP_BASE:
        return None
    return f"edit {', '.join(map(str, n))}: 'address' counts from {APP_BASE:#x}, but the application of this image starts at {base:#x}; give 'offset'"


def refuse_addresses(pf: PatchFile, desc: tuple[int, ...] | None) -> None:
    if problem := address_problem(pf, desc):
        raise RefusedError(problem)


def load(path: str | Path) -> PatchFile:
    p = Path(path)
    return parse(p.read_text(encoding="utf-8"), str(p))


def to_toml(pf: PatchFile) -> str:
    """The TOML text for `pf`, including each edit's `anchor` when it has one. Round-trips through `parse` (checked
    before returning). Used by `mstarfw patch anchor` to write a copy of a patch file with anchors filled in; the
    original file is never rewritten in place."""
    lines = [f'name = "{pf.name}"']
    if pf.description:
        lines.append(f'description = "{pf.description}"')
    lines += [f'reason = "{pf.reason}"', f'evidence = "{pf.evidence}"']
    if pf.requires:
        lines.append("requires = [" + ", ".join(f'"{r}"' for r in pf.requires) + "]")
    lines += ["", "[applies-to]", f'family = "{pf.family}"']
    if pf.family_id:
        lines.append(f'family-id = "{pf.family_id}"')
    if pf.fw_version is not None:
        lines.append(f'fw-version = "{pf.fw_version}"')
    if pf.image_sha256:
        lines.append("image-sha256 = [" + ", ".join(f'"{s}"' for s in pf.image_sha256) + "]")
    if pf.target_crc32:
        lines += ["", "[applies-to.target-crc32]"] + [f'"{t}" = "{v:08x}"' for t, v in pf.target_crc32]
    for e in pf.edits:
        lines += ["", "[[edit]]", f'target = "{e.target}"', f"offset = {e.offset}", f'old = "{e.old.hex()}"', f'new = "{e.new.hex()}"']
        if e.evidence:
            lines.append(f'evidence = "{e.evidence}"')
        if e.note:
            lines.append(f'note = "{e.note}"')
        if e.anchor:
            lines.append(f'anchor = "{e.anchor}"')
        if e.anchor_sha256_16:
            lines += [f'anchor_sha256_16 = "{e.anchor_sha256_16}"', f"anchor_len = {e.anchor_len}", f"anchor_before = {e.anchor_before}"]
    for row, aid in pf.approvals:
        lines += ["", "[[approval]]", f'row = "{row}"', f'id = "{aid}"']
    text = "\n".join(lines) + "\n"
    parse(text, "to_toml")  # the written file must read back
    return text

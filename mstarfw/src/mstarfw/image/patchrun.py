"""Run a `PatchFile` on an image: applicability checks, the edits through `image.edit`, the writer, the
checksum logic and the preflight. Pure functions on bytes; nothing is written here and nothing leaves the process.

The result carries offsets, lengths, hashes and the checksum fix-ups; the only bytes it can show are those that came
from the patch file itself. Bytes of the image (the opaque partitions above all) are never put in a result.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass

from mstarfw import protected
from mstarfw.core.errors import FormatError, GuardError, MstarfwError, RefusedError
from mstarfw.core.io import sha256
from mstarfw.image import edit, fixcrc, preflight
from mstarfw.image.lint import sum16
from mstarfw.image.model import FirmwareImage
from mstarfw.image.patchfile import PatchFile, address_problem
from mstarfw.image.writer import write

SHOW = 32  # at most this many bytes of a patch edit are printed


@dataclass(frozen=True)
class Applies:
    what: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class EditRow:
    n: int
    target: str
    offset: int
    length: int
    old_sha: str
    new_sha: str
    old_hex: str  # from the patch file, truncated
    new_hex: str
    evidence: str


@dataclass(frozen=True)
class Fixup:
    field: str
    label: str
    offset: int
    old: int
    new: int
    width: int


@dataclass(frozen=True)
class Outcome:
    patch: PatchFile
    applies: tuple[Applies, ...]
    rows: tuple[EditRow, ...]
    fixups: tuple[Fixup, ...]
    out: bytes
    checks: tuple[preflight.Check, ...]
    sig_ack: int  # length of the signature-looking trailer string that was acknowledged (0 if none)
    sum16: tuple[int, int]

    @property
    def verdict(self) -> str:
        return "NO-GO" if any(c.status == preflight.FAIL for c in self.checks) else "GO"


def soc_of(img: FirmwareImage) -> str | None:
    boot = img.head[: img.prefix] if img.prefix <= len(img.head) else b""
    return "MST9U4" if b"MST9U4" in boot else ("MST9U" if b"MST9U" in boot else None)


def fw_version_of(img: FirmwareImage) -> str | None:
    m = re.search(rb"FW/ ?([ -~]{2,30})", img.app.content)
    return m.group(1).decode() if m else None


def _content(img: FirmwareImage, target: str) -> bytes | None:
    if target == "app":
        return img.app.content
    ident = int(target, 16)
    return img.part(ident).content if img.has_part(ident) else None


def applicability(img: FirmwareImage, data: bytes, patch: PatchFile) -> list[Applies]:
    rows = [Applies("family", soc_of(img) == patch.family, f"image {soc_of(img)}, patch {patch.family}")]
    if patch.fw_version is not None:
        rows.append(Applies("fw-version", fw_version_of(img) == patch.fw_version, f"image {fw_version_of(img)}, patch {patch.fw_version}"))
    if patch.image_sha256:
        h = sha256(data)
        rows.append(Applies("image-sha256", h in patch.image_sha256, f"image {h[:12]}, patch {', '.join(s[:12] for s in patch.image_sha256)}"))
    for target, want in patch.target_crc32:
        c = _content(img, target)
        have = None if c is None else zlib.crc32(c)
        rows.append(Applies(f"crc32[{target}]", have == want, f"image {'absent' if have is None else format(have, '08x')}, patch {want:08x}"))
    if problem := address_problem(patch, img.desc):
        rows.append(Applies("address", False, problem))
    return rows


def _apply_edits(img: FirmwareImage, patch: PatchFile) -> edit.EditResult:
    """Every edit is guarded against the old bytes (`edit.patch_*` semantics: same-length overwrite, `expected_old`, opaque and
    bounds refusals). Edits to one target are folded into ONE re-encode: recompressing the application once per edit would
    take minutes for a long patch."""
    res = edit.EditResult(img)
    for target in dict.fromkeys(e.target for e in patch.edits):
        content = bytearray(_content(res.image, target) or b"")
        original = bytes(content)  # anchor windows are hashes of the unpatched target
        if target != "app":
            edit._part(res.image, int(target, 16))  # refuses opaque partitions, absent ids
        for e in (e for e in patch.edits if e.target == target):
            if e.offset + e.length > len(content):
                raise FormatError(f"patch [{e.offset:#x}, {e.offset + e.length:#x}) leaves {target} ({len(content):#x} bytes)")
            edit._guard(bytes(content[e.offset:e.offset + e.length]), e.old, f"{target} at {e.offset:#x}")
            if not e.anchor_holds(original):
                raise GuardError(f"{target} at {e.offset:#x}: the {e.anchor_len} bytes around the edit do not hash to the recorded anchor "
                                 f"({e.anchor_sha256_16}); nothing changed")
            content[e.offset:e.offset + e.length] = e.new
        if target == "app":
            step = edit.replace_application(res.image, bytes(content), acknowledge_possible_signature=True)
        else:
            step = edit.replace_partition(res.image, int(target, 16), bytes(content), acknowledge_possible_signature=True)
        res = res.then(step)
    return res


def run(data: bytes, patch: PatchFile, *, acknowledge_signature: bool = False, catalogue: dict[str, dict] | None = None) -> Outcome:
    """Everything `check` and `apply` do, in memory. Raises `RefusedError`/`GuardError` (nothing partial is ever returned)."""
    img = FirmwareImage.parse(data)
    app_rows = applicability(img, data, patch)
    bad = [a for a in app_rows if not a.ok]
    if bad and not patch.reverse:
        raise RefusedError("patch does not apply to this image: " + "; ".join(f"{a.what} ({a.detail})" for a in bad))
    if bad:  # a revert still needs the family and version to match
        hard = [a for a in bad if a.what in ("family", "fw-version", "address")]
        if hard:
            raise RefusedError("revert does not apply to this image: " + "; ".join(f"{a.what} ({a.detail})" for a in hard))
    sig = img.possible_signature
    if sig and not acknowledge_signature:
        raise RefusedError(f"the image has a {sig}-character hex string after the trailer CRC-32 that may be a signature [I]. Any content edit "
                           "leaves it unverifiable (mstarfw never recomputes, bypasses or forges signatures). Pass --acknowledge-signature to "
                           "build a file anyway")
    if write(img) != data:
        raise RefusedError("the image does not round-trip byte for byte through the writer; refusing to build from it")
    # Protected domains. Fast pre-check on the application spans the edits name (before any re-encode), full diff check after.
    spans = [(e.offset, e.offset + e.length) for e in patch.edits if e.target == "app"]
    protected.enforce(data, None, approvals=patch.approvals, catalogue=catalogue, app_spans=spans)
    try:
        res = _apply_edits(img, patch)
    except GuardError as e:
        raise GuardError(f"{e}. The patch does not match this image (already applied, or a different build)") from None
    out = write(res.image)
    protected.enforce(data, out, approvals=patch.approvals, catalogue=catalogue, app_spans=spans)
    before = {(f.name, f.label): f for f in fixcrc.inspect(data)}
    after = {(f.name, f.label): f for f in fixcrc.inspect(out)}
    fixups = tuple(Fixup(f.name, f.label, f.offset, before[k].stored if k in before else -1, f.stored, f.width)
                   for k, f in after.items() if k not in before or before[k].stored != f.stored)
    if fixcrc.stale(out):  # round trip with fix-crc: the writer must already have left every checksum consistent
        raise MstarfwError("internal error: the written image has stale checksum fields: " + ", ".join(f.name for f in fixcrc.stale(out)))
    checks = tuple(preflight.run(out, data))
    rows = tuple(EditRow(i + 1, e.target, e.offset, e.length, sha256(e.old)[:12], sha256(e.new)[:12], e.old[:SHOW].hex() + ("..." if e.length > SHOW else ""),
                         e.new[:SHOW].hex() + ("..." if e.length > SHOW else ""), e.evidence or patch.evidence)
                 for i, e in enumerate(patch.edits))
    return Outcome(patch, tuple(app_rows), rows, fixups, out, checks, sig, (sum16(data), sum16(out)))

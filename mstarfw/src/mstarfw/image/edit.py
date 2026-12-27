"""Edit primitives on a `FirmwareImage`. Every function returns an `EditResult` (a NEW image and a change list);
the input image is never modified and nothing is written to disk.

Guards, in every primitive:
* `expected_old` (patches): the bytes you believe are there; a mismatch raises `GuardError` and changes nothing.
* opaque partitions (Secure R2 0109, HDCP key material 0817/0827, end marker) are refused, never decoded or edited.
* an image whose trailer holds a signature-looking hex string is refused unless `acknowledge_possible_signature=True`
  (the signature is never recomputed or forged; an edited image will not pass a verifier that checks it).
* the application of a full flash dump stays in its slot (`replace_application`: shorter streams are zero-padded up to the
  tail, longer ones are refused); update packages repack.
* a compressed partition is re-encoded with the stock compressor (`codecs.gzip133`), so re-encoding unchanged content
  gives back the original bytes. A partition stays in its slot unless `allow_resize=True`, which repacks later
  partitions and fixes the table, descriptor and CRCs when the image is written.

Change lists record offsets, lengths and SHA-256 of old and new bytes, never the bytes (so they are safe to print).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from mstarfw.codecs import deflate, gzip133
from mstarfw.core.errors import FormatError, GuardError, RefusedError
from mstarfw.core.io import sha256
from mstarfw.image.layout import SECURE_R2, WRITE_FLOOR
from mstarfw.image.model import Application, FirmwareImage, Part


STREAM_OVERHEAD = 8  # u32 inflated size + BE EF + CRC-16 after the DEFLATE stream (core.containers.build_partition_blob)


def resize_guard(old: FirmwareImage, new: FirmwareImage) -> None:
    """A resize is allowed only where the layout model says the span is free. A full flash dump has none: no partition
    may move and the file may not change length (the 16 MiB flash has no spare bytes between partitions). An update
    package may repack later partitions."""
    if old.package != "full-flash-dump":
        return
    lay_old, lay_new = old.layout_of(), new.layout_of()
    moved = sorted(f"{i:04x}" for i, (a, n) in lay_new.items() if i in lay_old and lay_old[i] != (a, n))
    grown = len(new.to_bytes()) - len(old.to_bytes())
    if moved or grown:
        raise RefusedError(f"a full flash dump keeps its layout: this resize would move {', '.join(moved) or 'nothing'} and change the "
                           f"file length by {grown:+d} bytes; shrink the content to fit its slot (try --fit) or build an update package")


@dataclass(frozen=True)
class Change:
    kind: str  # partition-replace | partition-patch | application-patch | application-replace | file-patch | restream
    target: str  # "0810", "application", "file"
    offset: int  # byte offset inside the target (0 for whole-target replaces)
    old_length: int
    new_length: int
    old_sha256: str
    new_sha256: str
    note: str = ""

    def as_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass(frozen=True)
class EditResult:
    image: FirmwareImage
    changes: tuple[Change, ...] = field(default_factory=tuple)

    def then(self, other: EditResult) -> EditResult:
        """Chain: `other` must have been made from `self.image`; the change lists are concatenated."""
        return EditResult(other.image, self.changes + other.changes)


def _signature_guard(img: FirmwareImage, acknowledge: bool) -> None:
    n = img.possible_signature
    if n and not acknowledge:
        raise RefusedError(f"the image has a {n}-character hex string after the partitions that may be a signature [I]. "
                           "mstarfw never recomputes or bypasses signatures; pass acknowledge_possible_signature to build a "
                           "file anyway (it will not be accepted by a verifier that checks it)")


def _part(img: FirmwareImage, ident: int) -> Part:
    if not img.has_part(ident):
        raise FormatError(f"no partition {ident:04x}")
    p = img.part(ident)
    if p.opaque:
        raise RefusedError(f"partition {ident:04x} is opaque and never replaced: {p.opaque_reason}")
    if p.read_only:
        raise RefusedError(f"partition {ident:04x} is never replaced: {p.read_only}")
    return p


def _swap(img: FirmwareImage, new: Part) -> FirmwareImage:
    return img.replacing(parts=tuple(new if p.ident == new.ident else p for p in img.parts))


def _guard(have: bytes, expected_old: bytes, where: str) -> None:
    if have != expected_old:
        raise GuardError(f"{where}: the bytes there are {have[:16].hex()}{'...' if len(have) > 16 else ''} "
                         f"({len(have)} bytes), expected {expected_old[:16].hex()}{'...' if len(expected_old) > 16 else ''}; nothing changed")


def replace_partition(img: FirmwareImage, ident: int, new_content: bytes, *, allow_resize: bool = False,
                      acknowledge_possible_signature: bool = False, stream: bytes | None = None) -> EditResult:
    """Partition `ident` carrying `new_content` (the decoded payload). `stream` (compressed partitions only) is a
    ready DEFLATE stream of `new_content`, e.g. from `image.fit.fit_stream`; it must inflate to `new_content`."""
    p = _part(img, ident)
    _signature_guard(img, acknowledge_possible_signature)
    old_len = p.length
    if p.compressed:
        if stream is None:
            stream = gzip133.compress(new_content, 9)  # the stock compressor: unchanged content re-encodes byte for byte
        elif deflate.inflate(stream, len(new_content))[0] != new_content:
            raise FormatError(f"the supplied stream for {p.label()} does not inflate to the new content")
        new = Part(p.ident, p.flags, p.address, None if allow_resize else p.slot, None, stream, new_content)
        try:
            new.blob()
        except RefusedError:
            if not allow_resize:
                raise RefusedError(f"new stream needs {len(stream) + STREAM_OVERHEAD} bytes (stream + u32 size + BE EF + CRC-16), "
                                   f"the slot is {p.slot}; use --allow-resize") from None
            raise
    else:
        if len(new_content) != p.slot and not allow_resize:
            raise RefusedError("raw partition length would change; use --allow-resize")
        new = Part(p.ident, p.flags, p.address, None if allow_resize else p.slot, None, None, new_content)
    ch = Change("partition-replace", p.label(), 0, len(p.content or b""), len(new_content), sha256(p.content or b""),
                sha256(new_content), f"stored {old_len} -> {new.length} bytes")
    return EditResult(_swap(img, new), (ch,))


def patch_partition(img: FirmwareImage, ident: int, offset: int, new: bytes, expected_old: bytes, *, allow_resize: bool = False,
                    acknowledge_possible_signature: bool = False) -> EditResult:
    """Overwrite `len(new)` bytes at `offset` in the decoded payload of partition `ident`. `expected_old` is required."""
    p = _part(img, ident)
    content = p.content or b""
    if len(new) != len(expected_old):
        raise FormatError("new and expected_old must have the same length (use replace_partition to resize)")
    if offset < 0 or offset + len(new) > len(content):
        raise FormatError(f"patch [{offset:#x}, {offset + len(new):#x}) leaves partition {p.label()} ({len(content):#x} bytes)")
    _guard(content[offset : offset + len(new)], expected_old, f"partition {p.label()} at {offset:#x}")
    res = replace_partition(img, ident, content[:offset] + new + content[offset + len(new):], allow_resize=allow_resize,
                            acknowledge_possible_signature=acknowledge_possible_signature)
    ch = Change("partition-patch", p.label(), offset, len(new), len(new), sha256(expected_old), sha256(new), res.changes[0].note)
    return EditResult(res.image, (ch,))


def replace_application(img: FirmwareImage, new_content: bytes, *, acknowledge_possible_signature: bool = False,
                        stream: bytes | None = None, keep_layout: bool | None = None) -> EditResult:
    """The application carrying `new_content` (inflated). `stream` is an optional ready DEFLATE stream of
    `new_content` (see `image.fit`).

    `keep_layout` (default: `FirmwareImage.keeps_layout`, True for a full flash dump and the Dell UP3218K files). Kept layout means the application slot
    (`len(stream) + pad` of the input), the 6-byte tail and every later partition stay at their stock offsets, so the file
    keeps its length: a shorter stream is followed by zero bytes up to the tail (`Application.pad`, the same layout as
    fwtool's) and the writer recomputes only the boot CRC-32 word and the
    trailer CRC-32; the descriptor end words and the length word at prefix+0x114a stay as they were. A stream longer than
    the slot is refused (RefusedError): on a 16 MiB flash dump nothing can move. Without it (update packages) the writer
    repacks the later partitions behind the new stream."""
    _signature_guard(img, acknowledge_possible_signature)
    if stream is None:
        stream = gzip133.compress(new_content, 9)
    elif deflate.inflate(stream, len(new_content))[0] != new_content:
        raise FormatError("the supplied application stream does not inflate to the new content")
    if keep_layout is None:
        keep_layout = img.keeps_layout
    pad = 0
    if keep_layout:
        slot = len(img.app.stream) + img.app.pad
        if len(stream) > slot:
            raise RefusedError(f"{'a full flash dump' if img.package == 'full-flash-dump' else 'this file'} keeps its layout: the new application stream is {len(stream)} bytes, its slot is {slot} "
                               f"({len(stream) - slot} too many); the tail and every later partition would move and the file would grow "
                               "past the flash; shrink the content to fit its slot (try --fit) or build an update package")
        pad = slot - len(stream)
    app = Application(stream, new_content, img.app.tail, pad)
    ch = Change("application-replace", "application", 0, len(img.app.content), len(new_content), sha256(img.app.content),
                sha256(new_content), f"stream {len(img.app.stream)} -> {len(stream)} bytes" + (f", slot kept (+{pad} zero bytes)" if pad else ""))
    return EditResult(img.replacing(app=app), (ch,))


def patch_application(img: FirmwareImage, offset: int, new: bytes, expected_old: bytes, *,
                      acknowledge_possible_signature: bool = False) -> EditResult:
    """Overwrite bytes at `offset` in the inflated application. `expected_old` is required."""
    c = img.app.content
    if len(new) != len(expected_old):
        raise FormatError("new and expected_old must have the same length")
    if offset < 0 or offset + len(new) > len(c):
        raise FormatError(f"patch [{offset:#x}, {offset + len(new):#x}) leaves the application ({len(c):#x} bytes)")
    _guard(c[offset : offset + len(new)], expected_old, f"application at {offset:#x}")
    res = replace_application(img, c[:offset] + new + c[offset + len(new):],
                              acknowledge_possible_signature=acknowledge_possible_signature)
    ch = Change("application-patch", "application", offset, len(new), len(new), sha256(expected_old), sha256(new), res.changes[0].note)
    return EditResult(res.image, (ch,))


def patch_file(img: FirmwareImage, address: int, new: bytes, expected_old: bytes, *,
               acknowledge_possible_signature: bool = False) -> EditResult:
    """Overwrite bytes at a FILE address inside one raw (uncompressed) non-opaque partition. Everything else
    (boot area, compressed or opaque partitions, Secure R2, the application) is refused: use `patch_partition` or
    `patch_application`, which work on decoded content."""
    _signature_guard(img, acknowledge_possible_signature)
    if address < WRITE_FLOOR:
        raise RefusedError(f"address {address:#x} is below {WRITE_FLOOR:#x} (boot and power-management area): never edited")
    place = img.layout_of()
    for p in img.parts:
        a, n = place[p.ident]
        if a <= address < a + n:
            if p.ident == SECURE_R2 or p.opaque:
                raise RefusedError(f"address {address:#x} is inside opaque partition {p.label()}: never edited")
            if p.compressed:
                raise RefusedError(f"address {address:#x} is inside compressed partition {p.label()}; use patch_partition")
            if address + len(new) > a + n:
                raise FormatError("patch crosses the end of the partition")
            return patch_partition(img, p.ident, address - a, new, expected_old, acknowledge_possible_signature=True)
    raise RefusedError(f"address {address:#x} is not inside a raw non-opaque partition")


def restream(img: FirmwareImage, streams: dict[int, bytes], app_stream: bytes | None = None) -> FirmwareImage:
    """The image with re-encoded DEFLATE streams (same decoded content): used to verify that the encoder reproduces the
    stored bytes. Partitions stay in their slots."""
    parts = tuple(Part(p.ident, p.flags, p.address, p.slot, None, streams[p.ident], p.content) if p.ident in streams else p
                  for p in img.parts)
    app = img.app if app_stream is None else Application(app_stream, img.app.content, img.app.tail, max(len(img.app.stream) + img.app.pad - len(app_stream), 0))
    return img.replacing(parts=parts, app=app)

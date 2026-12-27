"""`FirmwareImage`: one parsed MStar image as an immutable object model.

Parse once, read what you need, edit through `mstarfw.image.edit` (which returns a NEW image plus a change list) and
serialise with `to_bytes()` (`mstarfw.image.writer`). Round-trip law: `FirmwareImage.parse(d).to_bytes() == d` for every
firmware in the repository (tests/test_image_model.py). Nothing here prints, logs or writes files except `write_new`.

Secure R2 firmware (0109) and HDCP key material (0817, 0827) are OPAQUE parts: they carry `opaque_reason`, their
bytes are stored verbatim and are never decoded, listed or edited. The signature-looking trailer (`rest`) is carried
through unchanged and never recomputed.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from mstarfw.codecs import resources
from mstarfw.core import containers
from mstarfw.core.containers import FLAG_COMPRESSED, build_partition_blob
from mstarfw.core.errors import RefusedError
from mstarfw.core.io import sha256
from mstarfw.core.trailer import SIGNATURE_MIN, SIGNATURE_SCAN, hex_run
from mstarfw.image import access, opened
from mstarfw.image import layout as layout_mod

SUSPECT_SIGNATURE_MIN = SIGNATURE_MIN


@dataclass(frozen=True)
class Part:
    """One partition. `content` is the decoded payload (inflated for compressed parts, the stored bytes for raw
    parts, None for opaque parts). `stored` is the exact stored blob when untouched; an edit sets it to None and the
    writer rebuilds the blob (stream, size, BE EF, padding, CRC-16) into `slot` bytes (None: natural size)."""

    ident: int
    flags: int
    address: int  # where it was in the image it was parsed from (use FirmwareImage.layout_of for the current one)
    slot: int | None
    stored: bytes | None
    stream: bytes | None
    content: bytes | None
    opaque_reason: str | None = None
    read_only: str | None = None  # why `edit` refuses a part that a reading command may open (`FirmwareImage.view`)

    @property
    def compressed(self) -> bool:
        return bool(self.flags & FLAG_COMPRESSED)

    @property
    def opaque(self) -> bool:
        return self.opaque_reason is not None

    @property
    def kind(self) -> str | None:
        """Resource container kind of the decoded payload ('mst-strings', 'mst-bitmaps', 'tnof-font') or None."""
        return None if self.content is None else resources.detect(self.content)

    def blob(self) -> bytes:
        """The bytes this part occupies in the image."""
        if self.stored is not None:
            return self.stored
        if self.compressed:
            assert self.stream is not None and self.content is not None
            return build_partition_blob(self.stream, len(self.content), self.slot)
        assert self.content is not None
        if self.slot is not None and len(self.content) != self.slot:
            raise RefusedError(f"raw partition {self.ident:04x} length would change ({self.slot} -> {len(self.content)})")
        return self.content

    @property
    def length(self) -> int:
        return len(self.blob())

    def label(self) -> str:
        return f"{self.ident:04x}"


@dataclass(frozen=True)
class Application:
    """The compressed AEON application: DEFLATE `stream`, the 6-byte `tail` (u32 inflated size, u16) and `content`.
    `pad` zero bytes sit between the stream and the tail: a full flash dump keeps the tail at its stock offset when a
    shorter stream replaces the application (`edit.replace_application`), so the slot is `len(stream) + pad`."""

    stream: bytes
    content: bytes
    tail: bytes
    pad: int = 0


@dataclass(frozen=True)
class FirmwareImage:
    head: bytes  # [0, prefix + 0x3800): boot area, table and descriptor exactly as parsed; the writer patches a copy
    prefix: int
    table_at: int
    descriptor_at: int
    desc: tuple[int, ...]  # descriptor words as parsed
    table: tuple[int, ...]  # partition ids in table order
    app: Application
    gap: bytes  # between the application and the first partition
    parts: tuple[Part, ...]  # in address order
    rest: bytes  # everything after the trailer CRC-32 (on Dell: the signature-looking hex string)
    source_sha256: str | None = None
    rows: tuple[int, ...] = ()  # table row of each id in `table` (empty: row i is entry i)
    quirks: tuple[dict, ...] = ()  # tolerated table rows (placeholders, header-carried lengths): kept in the table bytes as parsed
    trailer_unused: bool = False  # the trailer CRC-32 field is zero in the source and stays zero (`core.trailer`)
    whole_file_crc: bool = False  # the last four bytes are a CRC-32 of the whole file: the writer computes it
    loose: tuple[Part, ...] = ()  # partitions whose length is in their own header; only in a `view`, never written

    # ---- construction -------------------------------------------------------------------------------------
    @classmethod
    def parse(cls, data: bytes) -> FirmwareImage:
        img = containers.parse_image(data)
        parts = tuple(
            Part(p.entry.ident, p.entry.flags, p.entry.address, p.entry.length, p.raw, p.stream, p.content, p.opaque_reason)
            if p.compressed and not p.opaque_reason else
            Part(p.entry.ident, p.entry.flags, p.entry.address, p.entry.length, p.raw, None,
                 None if p.opaque_reason else p.raw, p.opaque_reason)
            for p in img.partitions.values())
        return cls(data[: img.app_start], img.prefix, img.table_at, img.descriptor_at, img.desc,
                   tuple(e.ident for e in img.entries), Application(img.app_stream, img.app_content, img.app_tail, img.app_pad), img.gap,
                   parts, img.rest, sha256(data), img.rows, img.quirks, img.trailer_unused, img.whole_file_crc)

    @classmethod
    def read(cls, path: str | Path, member: str | None = None) -> FirmwareImage:
        """Parse a firmware file, or a ZIP holding one (`member` picks the ZIP member)."""
        from mstarfw.image import identify

        data = identify.read_firmware(path, member)
        return cls.parse(data).closed(access.closed_ids(data))

    @classmethod
    def view(cls, path: str | Path, member: str | None = None) -> FirmwareImage:
        """`read` for a command that only reads: with the menu partitions 0817 and 0827 of listed files and with loose
        partitions (`image.opened`). `edit` refuses them."""
        from mstarfw.image import identify

        return cls.view_of(identify.read_firmware(path, member))

    @classmethod
    def view_of(cls, data: bytes) -> FirmwareImage:
        """`view` of an image in memory."""
        ids = access.closed_ids(data)
        img = cls.parse(data).closed(ids)
        menu = opened.menu_ids(img.source_sha256)
        parts = []
        for p in img.parts:
            if p.ident in menu and p.stored is not None and (found := opened.menu(p.ident, len(p.stored), p.flags, p.stored)) is not None:
                p = replace(p, stream=found[0], content=found[1], opaque_reason=None, read_only=opened.READ_ONLY)
            parts.append(p)
        table = [containers.Entry(p.ident, p.address, len(p.stored or b""), p.flags) for p in img.parts]
        never = ids | frozenset(containers.OPAQUE_IDS) | {p.ident for p in img.parts}
        loose = tuple(Part(x.ident, x.flags, x.address, x.length, x.raw, x.stream, x.content, None, f"{opened.LOOSE_ONLY}; {x.note}")
                      for x in opened.loose(data, img.quirks, table, img.desc[3], never))
        return replace(img, parts=tuple(parts), loose=loose)

    def closed(self, ids: frozenset[int]) -> FirmwareImage:
        """The same image with the partitions in `ids` opaque (stored bytes carried, contents gone); see `image.access`."""
        if not any(p.ident in ids and not p.opaque for p in self.parts):
            return self
        return self.replacing(parts=tuple(replace(p, stream=None, content=None, opaque_reason=access.CLOSED_WHY)
                                          if p.ident in ids and not p.opaque else p for p in self.parts))

    # ---- reading ------------------------------------------------------------------------------------------
    @property
    def partitions(self) -> dict[int, Part]:
        return {p.ident: p for p in self.parts}

    def part(self, ident: int) -> Part:
        for p in self.parts:
            if p.ident == ident:
                return p
        raise KeyError(f"no partition {ident:04x}")

    def has_part(self, ident: int) -> bool:
        return any(p.ident == ident for p in self.parts)

    @property
    def app_start(self) -> int:
        return self.prefix + containers.PREFIX_LENGTH

    def to_bytes(self) -> bytes:
        from mstarfw.image import writer

        return writer.write(self)

    def sha256(self) -> str:
        return sha256(self.to_bytes())

    def layout_of(self) -> dict[int, tuple[int, int]]:
        """ident -> (address, length) as the writer will place them."""
        from mstarfw.image import writer

        return writer.place(self)[1]

    def places(self) -> dict[int, tuple[int, int]]:
        """`layout_of` with the loose partitions, 16-byte header included."""
        return self.layout_of() | {p.ident: (p.address, p.slot or 0) for p in self.loose}

    def layout(self) -> layout_mod.Layout:
        """The tolerant structural layout (`image.layout.scan`) of the serialised image."""
        return layout_mod.scan(self.to_bytes())

    @property
    def possible_signature(self) -> int:
        """Length of a long ASCII hex run in the trailer (Dell: 264, probably a signature [I]); 0 if none."""
        best = hex_run(self.rest[:SIGNATURE_SCAN])
        return best if best >= SUSPECT_SIGNATURE_MIN else 0

    @property
    def package(self) -> str:
        """'full-flash-dump' or 'update-package' (a long trailer or a 16 MiB file means a flash dump; one with a CRC-32 of the whole file is
        an update file, whatever follows its trailer)."""
        return "full-flash-dump" if len(self.rest) > 1024 and not self.whole_file_crc or len(self.to_bytes()) >= 16 << 20 else "update-package"

    @property
    def keeps_layout(self) -> bool:
        """True when nothing behind the application may move: a flash dump, or a partition at a fixed address behind the trailer."""
        return self.package == "full-flash-dump" or any(q["kind"] == "header-length" for q in self.quirks)

    def region_list(self) -> list[dict]:
        """Opaque regions, by offset and length only."""
        regions = [{"name": "boot-and-pm", "offset": 0, "length": self.prefix, "reason": "8051 stub, loader, PM code, descriptor"}]
        place = self.layout_of()
        for p in self.parts:
            if p.opaque:
                regions.append({"name": f"partition-{p.ident:04x}", "offset": place[p.ident][0], "length": place[p.ident][1],
                                "reason": p.opaque_reason})
        return regions

    def checks(self) -> dict[str, bool]:
        """The integrity checks of the serialised image: descriptor CRC-32, trailer position, and the trailer and whole-file CRC-32 where used."""
        return containers.parse_image(self.to_bytes()).checks

    def describe(self) -> dict:
        data = self.to_bytes()
        place = self.layout_of()
        return {
            "length": len(data), "sha256": sha256(data), "descriptor_at": self.descriptor_at, "prefix": self.prefix,
            "table_at": self.table_at, "end": self.app_start + len(self.app.stream) + self.app.pad + 6,
            "app_stream": {"offset": self.app_start, "length": len(self.app.stream), "inflated": len(self.app.content)},
            "checks": self.checks(),
            "partitions": [{"id": p.label(), "address": place[p.ident][0], "length": place[p.ident][1], "flags": p.flags,
                            "compressed": p.compressed, "opaque": p.opaque_reason,
                            "inflated": None if p.content is None or not p.compressed else len(p.content)} for p in self.parts],
        }

    # ---- editing support (used by mstarfw.image.edit) ----------------------------------------------------------
    def replacing(self, *, parts: tuple[Part, ...] | None = None, app: Application | None = None) -> FirmwareImage:
        return replace(self, parts=self.parts if parts is None else parts, app=self.app if app is None else app)

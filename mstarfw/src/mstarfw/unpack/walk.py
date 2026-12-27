"""Walk a container chain (pkg, exe, zip, 7z, gzip, cpio) down to the images, read only.

`walk(data, name, on_image=...)` sniffs the bytes, lists the members of a container (sizes and sha256), recurses into the
ones that are containers themselves (depth and size limits from `limits`) and calls `on_image(path, data)` for every leaf
that is a firmware image candidate (an MStar descriptor image or a raw 8051 image); its return value is kept on the node.
`on_leaf(name, data)` is called for every other plain file.
Nothing is executed, installed or written. A member that is refused (bad name, symlink, encrypted) is listed with the reason.
"""

from __future__ import annotations

from collections.abc import Callable
import re
from dataclasses import dataclass, field
from typing import Any

from mstarfw.core.containers import TABLE_MAGIC
from mstarfw.image import raw8051
from mstarfw.unpack import cpio, sevenzip, upg3, xar, zipx
from mstarfw.unpack.limits import DEFAULT, Limits, Member, UnpackError, inflate, sha256_hex

MAGIC_LABELS = ((b"\xcf\xfa\xed\xfe", "mach-o"), (b"\xca\xfe\xba\xbe", "mach-o-universal"), (b"%PDF", "pdf"), (b"MZ", "pe-exe"),
                (b"\x7fELF", "elf"), (b"bplist", "plist"), (b"<?xml", "xml"), (b"PK\x03\x04", "zip"))
# Members that look like key or certificate blobs are listed by name and size only: never hashed, never opened.
KEYLIKE = re.compile(r"(^|/)(cert\d*\.dat|[^/]*\.(pem|key|p12|pfx|der|crt|cer)|[^/]*key[^/]*)$", re.I)


@dataclass
class Node:
    name: str
    kind: str
    size: int
    sha256: str | None = None
    children: list[Node] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    refused: str | None = None
    image: Any = None

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def images(self) -> list[Node]:
        return [n for n in self.walk() if n.kind in ("mstar-image", "raw-8051")]

    def as_dict(self) -> dict:
        d: dict[str, Any] = {"name": self.name, "kind": self.kind, "size": self.size, "sha256": self.sha256}
        if self.refused:
            d["refused"] = self.refused
        if self.notes:
            d["notes"] = list(self.notes)
        if self.children:
            d["children"] = [c.as_dict() for c in self.children]
        return d


def classify(data: bytes) -> str:
    """The container or leaf kind of `data` by its first bytes and structure (no parsing beyond that)."""
    if xar.sniff(data):
        return "xar"
    if data[:2] == b"\x1f\x8b":
        return "gzip"
    if cpio.sniff(data):
        return "cpio"
    if sevenzip.sniff(data):
        return "7z"
    if upg3.sniff(data):
        return "upg3"
    z = zipx.sniff(data)
    if z:
        return z
    if TABLE_MAGIC in data[:1 << 20] and data.find(TABLE_MAGIC) >= 0x2000:
        return "mstar-image"
    if raw8051.detect(data):
        return "raw-8051"
    for m, label in MAGIC_LABELS:
        if data.startswith(m):
            return label
    return "file"


def _members(kind: str, data: bytes, lim: Limits, name: str) -> list[Member]:
    if kind == "xar":
        return xar.members(data, lim)
    if kind == "cpio":
        return cpio.members(data, lim)
    if kind in ("zip", "exe-zip"):
        return zipx.members(data, lim)
    if kind == "7z":
        return sevenzip.members(data, lim)
    if kind == "gzip":
        blob = inflate(data, lim, what=f"gzip {name}")
        return [Member(name[:-3] if name.endswith(".gz") else f"{name}.gunzip", len(blob), "file", sha256_hex(blob), blob)]
    if kind == "upg3":
        return [Member(n, len(b), "file", sha256_hex(b), b) for n, b in upg3.copies(data)]
    return []


def walk(data: bytes, name: str, lim: Limits = DEFAULT, on_image: Callable[[str, bytes], Any] | None = None, depth: int = 0,
         path: str = "", on_leaf: Callable[[str, bytes], None] | None = None) -> Node:
    kind = classify(data)
    node = Node(name, kind, len(data), sha256_hex(data))
    here = f"{path}/{name}" if path else name
    if kind in ("mstar-image", "raw-8051"):
        if on_image is not None:
            node.image = on_image(here, data)
        return node
    if kind in ("xar", "gzip", "cpio", "zip", "exe-zip", "7z", "upg3"):
        if depth >= lim.max_depth:
            node.notes.append(f"depth limit {lim.max_depth} reached: not opened")
            return node
        if kind == "upg3":
            node.notes.append("UPG3 manifest not read (encrypted; not decoded by this project)")
        if kind == "exe-zip":
            node.notes.append("PE self-extractor stub is only bytes; never run. The embedded ZIP was read as data")
        try:
            mem = _members(kind, data, lim, name)
        except UnpackError as e:
            node.refused = str(e)
            return node
        skipped = sum(1 for m in mem if m.kind == "dir")
        if skipped:
            node.notes.append(f"{skipped} directories not listed")
        for m in mem:
            if m.kind == "dir":
                continue
            if KEYLIKE.search(m.name):
                node.children.append(Node(m.name, "file", m.size, None, notes=["key- or certificate-like name: not hashed, not opened"]))
                continue
            if m.data is None:
                node.children.append(Node(m.name, m.kind, m.size, m.sha256, refused=m.refused))
                continue
            try:
                node.children.append(walk(m.data, m.name, lim, on_image, depth + 1, here, on_leaf))
            except UnpackError as e:
                node.children.append(Node(m.name, "file", m.size, m.sha256, refused=str(e)))
        return node
    for m, label in MAGIC_LABELS:
        if data.startswith(m):
            node.kind = label
    if on_leaf is not None and node.kind == "file":
        on_leaf(name, data)
    return node

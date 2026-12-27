"""Safety limits shared by every unpacker: names, sizes, ratios, depth, and a bounded inflate."""

from __future__ import annotations

import hashlib
import zlib
from dataclasses import dataclass, field

from mstarfw.core.errors import MstarfwError


class UnpackError(MstarfwError):
    """A container could not be opened safely (bomb, bad name, malformed structure)."""


@dataclass(frozen=True)
class Limits:
    max_member: int = 256 << 20  # one member, after inflate
    max_total: int = 1 << 30  # all members of one container, after inflate
    max_members: int = 20000
    max_ratio: int = 2000  # inflated size over stored size, applied once a member is larger than ratio_floor
    ratio_floor: int = 8 << 20
    max_depth: int = 6


DEFAULT = Limits()


@dataclass
class Member:
    """One member of a container. `data` is the bytes in memory (None when not read: too big, refused, encrypted, a link)."""

    name: str
    size: int
    kind: str = "file"  # file | dir | symlink | other
    sha256: str | None = None
    data: bytes | None = field(default=None, repr=False)
    refused: str | None = None

    def row(self) -> dict:
        r = {"name": self.name, "size": self.size, "kind": self.kind, "sha256": self.sha256}
        if self.refused:
            r["refused"] = self.refused
        return r


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def name_problem(name: str) -> str | None:
    """Why `name` is not a safe member name (None when it is). A relative path with plain components is fine."""
    if not name or "\x00" in name:
        return "empty or NUL in name"
    n = name.replace("\\", "/")
    if n.startswith("/") or (len(n) > 1 and n[1] == ":" and n[0].isalpha()):
        return "absolute path"
    parts = [p for p in n.split("/") if p not in ("", ".")]
    if ".." in parts:
        return "path traversal (..)"
    if not parts:
        return "empty name"
    return None


def clean_name(name: str) -> str:
    return "/".join(p for p in name.replace("\\", "/").split("/") if p not in ("", "."))


def check_ratio(size: int, stored: int, lim: Limits, what: str) -> None:
    if size > lim.max_member:
        raise UnpackError(f"{what}: {size} bytes exceeds the member limit {lim.max_member}")
    if size > lim.ratio_floor and size > max(stored, 1) * lim.max_ratio:
        raise UnpackError(f"{what}: inflates {size} from {stored} bytes (ratio over {lim.max_ratio}): refused as a bomb")


def inflate(data: bytes, lim: Limits, *, wbits: int = 31, what: str = "stream") -> bytes:
    """Bounded zlib/gzip inflate (wbits 31 gzip, 15 zlib, -15 raw): never produces more than the limits allow."""
    d = zlib.decompressobj(wbits)
    out, total, buf = [], 0, data
    try:
        while not d.eof:
            chunk = d.decompress(buf, 1 << 20)
            buf = d.unconsumed_tail
            total += len(chunk)
            out.append(chunk)
            check_ratio(total, max(len(data), 1), lim, what)
            if not chunk and not buf:
                break
    except zlib.error as e:
        raise UnpackError(f"{what}: not a valid compressed stream ({e})") from e
    if not d.eof:
        raise UnpackError(f"{what}: compressed stream is truncated")
    return b"".join(out)


class Budget:
    """Counts the members and bytes of one container against the limits."""

    def __init__(self, lim: Limits = DEFAULT) -> None:
        self.lim, self.members, self.total = lim, 0, 0

    def take(self, size: int, what: str) -> None:
        self.members += 1
        self.total += size
        if self.members > self.lim.max_members:
            raise UnpackError(f"{what}: more than {self.lim.max_members} members")
        if self.total > self.lim.max_total:
            raise UnpackError(f"{what}: total size over {self.lim.max_total} bytes")

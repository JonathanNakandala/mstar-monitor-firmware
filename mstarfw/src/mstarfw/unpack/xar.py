"""xar (the macOS flat `.pkg`) reader: header, zlib TOC, heap members. Read only, nothing is executed or installed.

Layout: 28-byte big-endian header (`xar!`, header size, version, TOC compressed and uncompressed length, checksum
algorithm), then the zlib-compressed XML table of contents, then the heap that every member points into. Member data is
stored with `application/x-gzip` (a zlib stream), `application/octet-stream` (raw) or `application/x-bzip2` (listed, not read).
"""

from __future__ import annotations

import struct
import xml.etree.ElementTree as ET

from mstarfw.unpack.limits import DEFAULT, Budget, Limits, Member, UnpackError, check_ratio, clean_name, inflate, name_problem, sha256_hex

MAGIC = b"xar!"
TOC_CAP = 8 << 20


def sniff(data: bytes) -> bool:
    return data[:4] == MAGIC


def _toc(data: bytes, lim: Limits) -> tuple[ET.Element, int]:
    if len(data) < 28:
        raise UnpackError("xar: truncated header")
    _, hsize, _ver, clen, ulen, _alg = struct.unpack(">4sHHQQI", data[:28])
    if hsize < 28 or hsize + clen > len(data) or ulen > TOC_CAP:
        raise UnpackError("xar: header or table of contents out of range")
    raw = inflate(data[hsize:hsize + clen], lim, wbits=15, what="xar table of contents")
    if len(raw) != ulen or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise UnpackError("xar: table of contents length mismatch or DTD present")
    return ET.fromstring(raw), hsize + clen


def _text(el: ET.Element, tag: str) -> str | None:
    c = el.find(tag)
    return None if c is None else (c.text or "").strip()


def _walk(el: ET.Element, prefix: str):
    for f in el.findall("file"):
        name = _text(f, "name") or ""
        bad = name_problem(name) or ("/" in name and "component with a slash") or None
        full = f"{prefix}{name}" if not bad else name
        yield f, full, bad
        if not bad:
            yield from _walk(f, full + "/")


def members(data: bytes, lim: Limits = DEFAULT, *, read: bool = True) -> list[Member]:
    """Every member of the archive. Directories and links are listed, never read; a bad name is `refused`."""
    root, heap = _toc(data, lim)
    toc = root.find("toc")
    if toc is None:
        raise UnpackError("xar: no table of contents element")
    budget, out = Budget(lim), []
    for f, full, bad in _walk(toc, ""):
        ftype = _text(f, "type") or "file"
        d = f.find("data")
        size = int(_text(d, "size") or 0) if d is not None else 0
        budget.take(size, "xar")
        kind = {"file": "file", "directory": "dir", "symlink": "symlink"}.get(ftype, "other")
        m = Member(clean_name(full) if not bad else full, size, kind)
        if bad:
            m.refused = bad
        elif kind == "symlink":
            m.refused = "symlink (never followed)"
        elif kind == "file" and d is not None and read:
            off, length = int(_text(d, "offset") or 0), int(_text(d, "length") or 0)
            style = (d.find("encoding").get("style") if d.find("encoding") is not None else "application/octet-stream")
            if heap + off + length > len(data) or length < 0:
                raise UnpackError(f"xar: member {full} points outside the archive")
            stored = data[heap + off:heap + off + length]
            check_ratio(size, length, lim, f"xar member {full}")
            if style == "application/x-gzip":
                blob = inflate(stored, lim, wbits=15, what=f"xar member {full}")
            elif style == "application/octet-stream":
                blob = stored
            else:
                m.refused = f"encoding {style} not supported"
                out.append(m)
                continue
            if len(blob) != size:
                raise UnpackError(f"xar: member {full} has {len(blob)} bytes, the table says {size}")
            m.data, m.sha256 = blob, sha256_hex(blob)
        out.append(m)
    return out

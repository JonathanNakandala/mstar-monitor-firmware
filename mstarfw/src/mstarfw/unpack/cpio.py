"""cpio reader (odc `070707` and newc `070701/070702`), the format inside a macOS installer Payload. Read only."""

from __future__ import annotations

from mstarfw.unpack.limits import DEFAULT, Budget, Limits, Member, UnpackError, check_ratio, clean_name, name_problem, sha256_hex

S_IFMT, S_IFREG, S_IFDIR, S_IFLNK = 0o170000, 0o100000, 0o040000, 0o120000


def sniff(data: bytes) -> bool:
    return data[:6] in (b"070707", b"070701", b"070702")


def _num(b: bytes, base: int) -> int:
    try:
        return int(b, base)
    except ValueError as e:
        raise UnpackError("cpio: malformed header field") from e


def members(data: bytes, lim: Limits = DEFAULT) -> list[Member]:
    budget, out, pos = Budget(lim), [], 0
    while pos + 6 <= len(data):
        magic = data[pos:pos + 6]
        if magic == b"070707":  # odc: 76-byte header, octal fields
            if pos + 76 > len(data):
                raise UnpackError("cpio: truncated header")
            mode, nsize, fsize, align = _num(data[pos + 18:pos + 24], 8), _num(data[pos + 59:pos + 65], 8), _num(data[pos + 65:pos + 76], 8), 1
            hdr = 76
        elif magic in (b"070701", b"070702"):  # newc: 110-byte header, hex fields, 4-byte alignment
            if pos + 110 > len(data):
                raise UnpackError("cpio: truncated header")
            mode, fsize, nsize, align = _num(data[pos + 14:pos + 22], 16), _num(data[pos + 54:pos + 62], 16), _num(data[pos + 94:pos + 102], 16), 4
            hdr = 110
        else:
            raise UnpackError(f"cpio: bad magic at {pos}")
        n0 = pos + hdr
        if n0 + nsize > len(data) or nsize < 1:
            raise UnpackError("cpio: name out of range")
        name = data[n0:n0 + nsize - 1].decode("utf-8", "replace")
        d0 = n0 + nsize
        if align == 4:
            d0 = (d0 + 3) & ~3
        if name == "TRAILER!!!":
            break
        if d0 + fsize > len(data):
            raise UnpackError(f"cpio: member {name!r} runs past the end")
        budget.take(fsize, "cpio")
        bad = name_problem(name) if name != "." else None
        kind = {S_IFREG: "file", S_IFDIR: "dir", S_IFLNK: "symlink"}.get(mode & S_IFMT, "other")
        m = Member(clean_name(name) if not bad and name != "." else name, fsize, kind)
        if name == ".":
            m.kind = "dir"
        elif bad:
            m.refused = bad
        elif kind == "symlink":
            m.refused = "symlink (never followed)"
        elif kind == "file":
            check_ratio(fsize, fsize, lim, f"cpio member {name}")
            m.data = data[d0:d0 + fsize]
            m.sha256 = sha256_hex(m.data)
        out.append(m)
        pos = d0 + fsize
        if align == 4:
            pos = (pos + 3) & ~3
    return out

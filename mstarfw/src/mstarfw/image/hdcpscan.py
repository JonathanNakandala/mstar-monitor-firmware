"""HDCP key-shape scan and file-name tripwire for `mstarfw publish-check`.

Why shapes and not hashes: HDCP key ranges are never hashed, not even in memory, so this module holds no reference bytes
and no hash of any key. It looks only at the TEXT of files in the working tree (tracked files and files about to be
tracked) and at file NAMES and SIZES. It never opens a firmware image, a key partition or anything under a `secure/`
directory, and it never returns, prints or logs matched text: a finding carries a rule name, a line number and a length.

Two rules (both severity `fail`, both can be suppressed only through the reviewed allowlist, pinned to the file hash):

* `hdcp-shape`: a block of bytes written as text whose LENGTH is a known key structure and whose statistics look like key
  material (many distinct byte values, no dominant value). Byte spellings read: plain hex (`ab12...`), separated hex
  (`ab 12`, `ab:12`, `0xab, 0x12`), escaped (`\\xab\\x12`), a hex dump spread over consecutive lines, and base64 (also PEM-like
  consecutive lines). A table of 40 or more consecutive lines holding one 5-byte (KSV) or 7-byte (56-bit device key) hex value each
  is reported the same way.
* `hdcp-tripwire`: a file whose NAME has a key-material word (hdcp, ksv, lc128, key, keys, keyset, keyblob, pmkey, or `dump` on a `.bin`)
  and whose SIZE is a key structure size (raw, hex-encoded or base64-encoded, see `KEY_SIZES`), or any file under a directory named `secure`.
  The tripwire uses `stat` only; the content of a tripwire file is not read by this module.

`KEY_SIZES` (bytes): 16 (LC128 global constant), 280 (40 device keys of 7 bytes), 284 and 285 (key set with KSV, with or without a pad byte),
289 (PM key blob), 304, 308 (HDCP 1.x key files with header and checksum), 320, 384, 512 (round sizes of exported key stores),
522 (HDCP 2.x receiver certificate). A 16 byte block is only reported when the line or the lines next to it carry a key word
(`LC128_CONTEXT`), because 32 hex characters alone is the size of every MD5.
"""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

KEY_SIZES = frozenset({16, 280, 284, 285, 289, 304, 308, 320, 384, 512, 522})
BLOCK_SIZES = KEY_SIZES - {16}  # sizes accepted anywhere; 16 needs context
TABLE_WIDTHS = (5, 7)  # KSV, 56-bit device key
TABLE_MIN_ROWS = 40
DISTINCT_MIN = 0.55  # distinct byte values / min(length, 256); random bytes score about 0.66 at 289 bytes, 0.9 at 16
DOMINANT_MAX = 0.25  # no single value may make up more than this fraction
MAX_TEXT_BYTES = 8 * 1024 * 1024
MAX_PER_FILE = 5
KEY_WORDS = frozenset({"hdcp", "ksv", "lc128", "key", "keys", "keyset", "keyblob", "pmkey", "pm_key"})
LC128_CONTEXT = re.compile(r"lc128|hdcp|ksv|\bkey|secret|global.?constant", re.I)
HASH_WORD = re.compile(r"sha-?\d*|md5|hash|digest|checksum|fingerprint|crc", re.I)

_PLAIN = re.compile(r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{2}){8,}(?![0-9A-Fa-f])")
_TOKEN = r"(?:0[xX]|\\x)?[0-9A-Fa-f]{2}(?![0-9A-Za-z])"
_SEPARATED = re.compile(rf"(?<![0-9A-Za-z])(?:{_TOKEN}[ \t,:;.\-]*){{8,}}")
_TOKEN_RE = re.compile(r"(?:0[xX]|\\x)?([0-9A-Fa-f]{2})(?![0-9A-Za-z])")
_B64_LINE = re.compile(r"^[ \t]*[\"']?[A-Za-z0-9+/]{32,}={0,2}[\"',]?[ \t]*$")
_B64_EMBEDDED = re.compile(r"[A-Za-z0-9+/]{300,}={0,2}")
_TABLE_ROW = {w: re.compile(rf"(?<![0-9A-Fa-f])[0-9A-Fa-f]{{{2 * w}}}(?![0-9A-Fa-f])") for w in TABLE_WIDTHS}


@dataclass(frozen=True)
class ShapeHit:
    line: int  # 1-based first line of the block
    length: int  # bytes (or rows for a table)
    form: str  # hex | base64 | table


def key_like(data: bytes) -> bool:
    """Statistical shape of key material: many distinct byte values and no dominant one. Reads only the bytes it is given."""
    n = len(data)
    if n == 0:
        return False
    counts = [0] * 256
    for b in data:
        counts[b] += 1
    return sum(1 for c in counts if c) >= DISTINCT_MIN * min(n, 256) and max(counts) <= max(2, DOMINANT_MAX * n)


def _line_bytes(line: str) -> bytes:
    """The longest byte spelling on a line (plain or separated hex), or b'' when it has fewer than 8 bytes."""
    best = b""
    for m in _PLAIN.finditer(line):
        if len(m.group()) // 2 > len(best):
            best = binascii.unhexlify(m.group())
    for m in _SEPARATED.finditer(line):
        vals = bytes(int(t, 16) for t in _TOKEN_RE.findall(m.group()))
        if len(vals) > len(best):
            best = vals
    return best


_TAIL = re.compile(rf"(?<![0-9A-Za-z])(?:{_TOKEN}[ \t,:;.\-]*)+")


def _short_row(line: str) -> bytes:
    """The bytes of the last, shorter row of a fixed-width dump (1 to 7 byte tokens), or b''."""
    m = _TAIL.search(line)
    return bytes(int(t, 16) for t in _TOKEN_RE.findall(m.group())) if m else b""


def _hash_near(lines: list[str], i: int) -> bool:
    return any(HASH_WORD.search(x) for x in lines[max(0, i - 2):i + 1])


def _hex_blocks(lines: list[str], out: list[ShapeHit]) -> None:
    rows = [_line_bytes(x) for x in lines]
    i, n = 0, len(lines)
    while i < n:
        if not rows[i]:
            i += 1
            continue
        j = i
        while j < n and rows[j]:
            j += 1
        widths = {len(r) for r in rows[i:j]}
        if j - i >= 2 and len(widths) == 1 and j < n:  # a dump's last row is shorter than the others
            tail = _short_row(lines[j])
            if tail and len(tail) < next(iter(widths)):
                rows[j] = tail
                j += 1
        data = b"".join(rows[i:j])  # the whole streak of consecutive byte lines is one block; sub-ranges are not tried (a table of hashes sums to many sizes)
        if len(data) in BLOCK_SIZES and key_like(data) and not _hash_near(lines, i):
            out.append(ShapeHit(i + 1, len(data), "hex"))
        elif j == i + 1 and len(data) == 16 and key_like(data) and LC128_CONTEXT.search(" ".join(lines[max(0, i - 2):i + 1])) and not _hash_near(lines, i):
            out.append(ShapeHit(i + 1, 16, "hex"))
        i = j


def _decode_b64(text: str) -> bytes:
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        return b""


def _base64_blocks(lines: list[str], out: list[ShapeHit]) -> None:
    i, n = 0, len(lines)
    while i < n:
        if not _B64_LINE.match(lines[i]):
            i += 1
            continue
        j = i
        while j < n and _B64_LINE.match(lines[j]):
            j += 1
        if j - i >= 2 and j < n and re.fullmatch(r"[ \t]*[A-Za-z0-9+/]{2,}={0,2}[ \t]*", lines[j]):  # the last line of a wrapped value is short
            j += 1
        text = "".join(re.sub(r"[^A-Za-z0-9+/=]", "", x) for x in lines[i:j])
        data = _decode_b64(text)
        if len(data) in BLOCK_SIZES and key_like(data):
            out.append(ShapeHit(i + 1, len(data), "base64"))
        i = j
    for k, line in enumerate(lines):
        if _B64_LINE.match(line):
            continue  # whole-line values were handled as blocks above
        for m in _B64_EMBEDDED.finditer(line):
            data = _decode_b64(m.group())
            if len(data) in BLOCK_SIZES and key_like(data):
                out.append(ShapeHit(k + 1, len(data), "base64"))


def _tables(lines: list[str], out: list[ShapeHit]) -> None:
    for w, rx in _TABLE_ROW.items():
        run: list[tuple[int, str]] = []
        for i, line in enumerate(lines + [""]):
            found = rx.findall(line) if not HASH_WORD.search(line) else []
            if len(found) == 1 and len(re.sub(r"[^0-9A-Fa-f]", "", line)) <= 2 * w + 8:  # a row is one value plus an index or name
                run.append((i, found[0].lower()))
                continue
            letters = sum(1 for _, v in run if re.search(r"[a-f]", v))  # a column of decimal numbers is not a key table
            if len(run) >= TABLE_MIN_ROWS and len({v for _, v in run}) >= 0.9 * len(run) and letters >= 0.9 * len(run):
                out.append(ShapeHit(run[0][0] + 1, len(run), "table"))
            run = []


def scan_text(text: str) -> list[ShapeHit]:
    """Key-shaped blocks in `text`: line, length and spelling only. Never returns the matched text."""
    lines = text.splitlines()
    out: list[ShapeHit] = []
    _hex_blocks(lines, out)
    _base64_blocks(lines, out)
    _tables(lines, out)
    seen: set[tuple[int, int]] = set()
    uniq = []
    for h in sorted(out, key=lambda h: (h.line, h.length)):
        if (h.line, h.length) not in seen:
            seen.add((h.line, h.length))
            uniq.append(h)
    return uniq


def scan_bytes(data: bytes) -> list[ShapeHit]:
    """`scan_text` for a file's content; binary files (NUL in the first 8 KiB, not UTF-8, or over 8 MiB) are not text and give no hits."""
    if len(data) > MAX_TEXT_BYTES or b"\0" in data[:8192]:
        return []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return []
    return scan_text(text)


def in_secure_dir(rel: str) -> bool:
    """True when a directory component of the path is named `secure` (case-insensitive). The file itself is never opened then."""
    return any(p.lower() == "secure" for p in PurePosixPath(rel).parts[:-1])


def _size_set() -> frozenset[int]:
    sizes: set[int] = set(KEY_SIZES)
    for n in KEY_SIZES:
        sizes.update({2 * n, 2 * n + 1, 2 * n + 2})  # hex text, with a newline or CRLF
        b = 4 * ((n + 2) // 3)
        sizes.update({b, b + 1, b + 2})  # base64 text
    return frozenset(sizes)


TRIPWIRE_SIZES = _size_set()


def tripwire(rel: str, size: int | None) -> str | None:
    """Reason string (no content) when the NAME and SIZE of the path trip the wire, else None. `size` is from stat; None when unknown."""
    if in_secure_dir(rel):
        return "path under a directory named secure"
    name = PurePosixPath(rel).name.lower()
    tokens = [t for t in re.split(r"[^a-z0-9]+", name) if t]
    named = any(t in KEY_WORDS for t in tokens) or "pm_key" in name or (name.endswith(".bin") and "dump" in tokens)
    if named and size is not None and size in TRIPWIRE_SIZES:
        return f"key-like file name with a key structure size ({size} bytes)"
    return None

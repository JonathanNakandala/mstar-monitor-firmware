"""Generate mstar-py/vectors/gzip133.tsv, the golden vectors shared by cargo test and pytest.

Every expected value is computed by the plain Python code `mstarfw.codecs._pygzip133` (which reproduces the vendor's
`mscompress -c -u 0 -9` byte for byte on every Dell, LG and Dough partition). The values were first recorded with an
earlier compressor of this project; the present one gives the same. Deterministic: only the fixed LCG below.

Line format (tab separated, `#` comments): level <TAB> input <TAB> output_len <TAB> sha256 of the output, first 16 hex
Inputs: hex:<hex> | pat:zero:<n> | pat:ramp:<n> (byte i = i & 0xFF) |
        pat:lcg:<seed>:<n> (x = x*1664525 + 1013904223 mod 2^32 starting at seed, byte = x >> 24) |
        pat:words:<seed>:<n>:<alpha> (300 random words of 2 to 39 bytes below `alpha`, glued 70% of the time, else 1 to
        8 random bytes; the draws come from the same LCG, `x >> 24` mod the range) |
        pat:noisy:<seed>:<n>:<period>:<one_in> (a random block of `period` bytes repeated, each byte replaced by a random
        one when `below(one_in) == 0`; long hash chains with matches shorter than the nice length)

Run: poetry run python mstar-py/scripts/gen_gzip133_vectors.py [--check]
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "mstar-py" / "vectors" / "gzip133.tsv"
sys.path[:0] = [str(REPO / "mstarfw" / "src")]

from mstarfw.codecs import _pygzip133  # noqa: E402


class Lcg:
    def __init__(self, seed: int):
        self.x = seed & 0xFFFFFFFF

    def next(self) -> int:
        self.x = (self.x * 1664525 + 1013904223) & 0xFFFFFFFF
        return self.x >> 24

    def below(self, n: int) -> int:
        return self.next() % n


def pattern(spec: str) -> bytes:
    kind, *rest = spec.split(":")
    if kind == "hex":
        return bytes.fromhex(rest[0])
    assert kind == "pat"
    name, args = rest[0], [int(a) for a in rest[1:]]
    if name == "zero":
        return bytes(args[0])
    if name == "ramp":
        return bytes(i & 0xFF for i in range(args[0]))
    if name == "lcg":
        g = Lcg(args[0])
        return bytes(g.next() for _ in range(args[1]))
    if name == "words":
        seed, n, alpha = args
        g = Lcg(seed)
        words = [bytes(g.below(alpha) for _ in range(2 + g.below(38))) for _ in range(300)]
        out = bytearray()
        while len(out) < n:
            if g.below(10) < 7:
                out += words[g.below(300)]
            else:
                out += bytes(g.next() for _ in range(1 + g.below(8)))
        return bytes(out[:n])
    if name == "noisy":
        seed, n, period, one_in = args
        g = Lcg(seed)
        block = [g.next() for _ in range(period)]
        out = bytearray()
        for i in range(n):
            out.append(g.next() if g.below(one_in) == 0 else block[i % period])
        return bytes(out)
    raise ValueError(spec)


def inputs() -> list[tuple[int, str]]:
    rows = [(9, "hex:")] + [(9, f"hex:{b:02x}") for b in (0, 0x61, 0xA5, 0xFF)]
    rows += [(9, "hex:" + "ab" * k) for k in (2, 3, 4, 5, 258, 259, 260, 261, 300)]
    rows += [(9, "hex:" + "6162" * 1000), (9, "hex:" + "616263" * 700)]
    for n in (1, 2, 3, 4, 100, 4095, 4096, 4097, 32767, 32768, 32769, 65535, 65536, 65537, 70000, 140000):
        rows.append((9, f"pat:lcg:5:{n}"))
    for n in (258, 259, 260, 261, 262, 517, 518, 519, 40000, 100000):
        rows.append((9, f"pat:zero:{n}"))
    rows += [(9, "pat:ramp:70000"), (9, "pat:ramp:300")]
    for seed, n, alpha in ((1, 90000, 16), (2, 200000, 4), (3, 60000, 2), (4, 33000, 256), (5, 20000, 3)):
        rows.append((9, f"pat:words:{seed}:{n}:{alpha}"))
    for seed, n, period, one_in in ((1, 60000, 20, 64), (2, 80000, 16, 100), (3, 40000, 7, 50), (4, 70000, 33, 40)):
        rows.append((9, f"pat:noisy:{seed}:{n}:{period}:{one_in}"))
    rows += [(8, "pat:noisy:1:60000:20:64"), (6, "pat:noisy:1:60000:20:64")]
    # the last match depends on what the window holds behind the input, and in the last four on what lies behind the window
    for seed, n, period, one_in in ((16, 5000, 64, 30), (1, 70000, 256, 30), (3, 70000, 256, 30), (1, 65536, 64, 40),
                                    (40, 65536, 64, 40), (1, 98303, 1024, 40), (1, 98304, 256, 40)):
        rows.append((9, f"pat:noisy:{seed}:{n}:{period}:{one_in}"))
    for level in (4, 5, 6, 7, 8):
        rows += [(level, "pat:words:1:50000:16"), (level, "pat:lcg:9:5000"), (level, "pat:zero:1000")]
    return rows


def render() -> str:
    lines = ["# gzip133 golden vectors; generator mstar-py/scripts/gen_gzip133_vectors.py (reference: _pygzip133)"]
    for level, spec in inputs():
        out = _pygzip133.compress(pattern(spec), level)
        lines.append(f"{level}\t{spec}\t{len(out)}\t{hashlib.sha256(out).hexdigest()[:16]}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    text = render()
    if "--check" in sys.argv:
        sys.exit(0 if OUT.read_text() == text else "gzip133.tsv is out of date")
    OUT.write_text(text)
    print(f"wrote {OUT} ({text.count(chr(10)) - 1} vectors)")

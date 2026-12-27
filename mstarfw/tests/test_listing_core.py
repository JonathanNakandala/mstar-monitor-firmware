"""The `Listing` cores: the memoised Python class and the Rust core against the original oracle `PyListing`.

The hash values differ between cores (Python's `hash()` against dense ids), so identity is checked on what the matcher uses:
the instruction count, addresses, mnemonics, operands, `index_of`, the partition of the hash stream (compared after
relabelling by first appearance, across the source and the target listing together), and the `ngram_index` buckets.
Native-dependent tests skip when `mstar_native` is not built."""

import itertools
import random

import pytest

from mstarfw.image import transfer as T
from mstarfw.image._pylisting import PyListing

rust = pytest.mark.skipif(T._native is None, reason="mstar_native listing core not built (see mstar-py/README.md)")


def relabel(values) -> list[int]:
    seen: dict = {}
    return [seen.setdefault(v, len(seen)) for v in values]


def build(core: str, lines, monkeypatch):
    if core == "oracle":
        return PyListing(lines)
    monkeypatch.setenv("MSTAR_LISTING_CORE", core)
    return T.Listing(lines)


def buckets(index: dict) -> list[tuple[int, ...]]:
    return sorted(tuple(v) for v in index.values())


def assert_same(ref: PyListing, got: T.Listing, caps=(6,)):
    assert len(got) == len(ref) and got.addr == ref.addr and got.mn == ref.mn
    assert [list(o) for o in got.ops] == ref.ops
    assert relabel(got.hash) == relabel(ref.hash)
    assert len(got.ops) == len(ref.ops) and (got.ops[-1:] == ref.ops[-1:])
    for a in ref.addr[::37] + [a + 1 for a in ref.addr[::53]] + [-1, 1 << 40]:
        assert got.index_of(a) == ref.index_of(a)
    for cap in caps:
        want, have = ref.ngram_index(cap), got.ngram_index(cap)
        assert buckets(have) == buckets(want) and len(have) == len(want)
        for k, v in itertools.islice(have.items(), 200):
            assert k == hash(tuple(got.hash[v[0]:v[0] + T.N]))


SYNTH = {
    "blank_comment_bad": ["", "; comment", "garbage", "100: bt.addi r1,-0x8", "   ", "zz: addi r1,r2", "108: jr r9", ": addi r1,r2", "10a:addi r1,r2",
                          "10c: ", "10e: bt.", "110: bg. r1"],
    "nop_runs": ["100: bn.nop", "102: nop", "104: nop.w", "106: bt.nopx r1", "108: addi r1,r1", "10a: bt.nop", "10c: nop  "],
    "dups_unsorted": ["200: addi r1,r2", "100: addi r1,r2", "200: addi r1,r2", "100: jr r9", "300: addi r1,r2"],
    "odd_operands": ["1: lwz r3,0x10(r4)", "2: lwz r3, 0x10(r4)", "3: lwz r3,0x10 (r4)", "4: movi r3,0X7", "5: movi r3,-0x0", "6: movi r3,0x0",
                     "7: movi r3,0x00ff", "8: movi r3,0x0100", "9: movi r3,-0x100", "a: add r3,,r4", "b: add r3,r4,", "c: jal 0204000",
                     "d: jal 204000 ", "e: jal  204000", "f: jal ABC", "10: bltu r3,r4,deadbeef", "11: bltu r3,r4,r12", "12: j T", "13: jal I",
                     "14: movi r3,0x1000", "15: foo 0x1(r2)(r3)", "16: foo (r1)", "17: foo 0x(r1)", "18: foo -0x1(r1)", "19: foo -0x2(r1)",
                     "1a: movi r3,-0x1", "1b: movi r3,-0x2", "1c: movi r3,-0x3", "1d: movi r3,0xFF", "1e: lwz r3,0x1000(r04)", "1f: jal 12ab",
                     "20: jal r3", "21: jal 12ab,r3", "22: beqz r3,12", "23: bge_x r1,40", "24: bgeu r1,40", "25: bt r1,40", "26: add 12ab", "27: movi r3,0x1_0"],
    "address_syntax": ["0x10: a r1", "0X20: a r1", "  30 : a r1", " 40: a r1", "5_0: a r1", "_60: a r1", "70_: a r1", "+80: a r1", "0x: a r1",
                       "0x_90: a r1", "a0: bt. r1", "b0: bg.add r1", "c0: b.add r1", "d0 : a r1", "0b1: a r1", "1__0: a r1", "\t1f: a r1"],
    "line_ends": ["100: bt.addi r1,-0x8\r\n", "102: bn.sw 0x4(r1),r9\n", "104: jr r9\r", "106: jr r9"],
    "truncated": ["100: bt.addi r1,-0x8", "102: bn.sw      0x4(r1", "104: bn.sw 0x4(r1),r", "10"],
    "whitespace": ["100:\tbt.addi\tr1,-0x8", "102: bt.addi\tr1,-0x8", "104: addi  r1 , -0x8", "106:  addi r1,-0x8  ", "108: \x1caddi r1,-0x8\x1d"],
    "empty": [],
}


def random_lines(seed: int, n: int = 3000) -> list[str]:
    rnd = random.Random(seed)
    mns = ["addi", "jal", "bt.jr", "bn.beqi", "bgtu", "lwz", "sw", "movhi", "nop", "bn.bf", "j", "ori", "bg.bnf", "mov", "add", "b.x"]
    ops = ["r1", "r2", "r12", "0x4", "-0x4", "0x1", "-0x1", "-0x2", "0xff", "0x100", "0x2044a0", "204000", "deadbeef", "T", "I", "K", "abc",
           "0x10(r1)", "-0x10(r2)", "0x1000(r3)", "-0x1(r4)", "-0x2(r4)", "0x(r1)", "x(r1)", "", " r1", "r1 ", "12ab", "0X5", "ff(r1)"]
    out = []
    for i in range(n):
        body = rnd.choice(mns) + (" " + ",".join(rnd.choice(ops) for _ in range(rnd.randint(0, 3))) if rnd.random() < 0.9 else "")
        out.append(f"{rnd.choice([i * 3, i, rnd.randint(0, 10 ** 6)]):x}: {body}")
    return out


# ---- the memoised Python core against the oracle ----------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(SYNTH))
def test_python_core_matches_the_oracle_on_synthetic_lines(name, monkeypatch):
    ref = PyListing(SYNTH[name])
    got = build("python", SYNTH[name], monkeypatch)
    assert got.core == "python" and got.hash == ref.hash  # same process, same function: the hash values are the oracle's
    assert_same(ref, got, caps=(0, 1, 6))


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_python_core_matches_the_oracle_on_random_lines(seed, monkeypatch):
    lines = random_lines(seed)
    assert_same(PyListing(lines), build("python", lines, monkeypatch), caps=(0, 2, 6, 50))


# ---- the Rust core against the oracle ---------------------------------------------------------------------------

@rust
@pytest.mark.parametrize("name", sorted(SYNTH))
def test_rust_core_matches_the_oracle_on_synthetic_lines(name, monkeypatch):
    got = build("rust", SYNTH[name], monkeypatch)
    assert got.core == "rust"
    assert_same(PyListing(SYNTH[name]), got, caps=(0, 1, 6))


@rust
@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_rust_core_matches_the_oracle_on_random_lines(seed, monkeypatch):
    lines = random_lines(seed)
    assert_same(PyListing(lines), build("rust", lines, monkeypatch), caps=(0, 2, 6, 50))


@rust
def test_rust_ids_are_shared_across_listings(monkeypatch):
    lines = random_lines(7, 800)
    a, b = build("rust", lines[:500], monkeypatch), build("rust", lines[300:], monkeypatch)
    ra, rb = PyListing(lines[:500]), PyListing(lines[300:])
    assert relabel(a.hash + b.hash) == relabel(ra.hash + rb.hash)


@rust
def test_rust_core_refuses_input_it_does_not_reproduce(monkeypatch):
    for lines in (["100: addi r1,é"], ["-5: addi r1,r2"], ["1ffffffff: addi r1,r2"]):
        PyListing(lines)  # the oracle takes them
        with pytest.raises(ValueError, match="MSTAR_LISTING_CORE=rust cannot parse"):
            build("rust", lines, monkeypatch)
    assert len(build("rust", ["-5: nop", "100: addi r1,r2"], monkeypatch)) == 1  # a skipped line is never an error


@rust
def test_rust_core_reads_a_file_and_an_iterator(tmp_path, monkeypatch):
    lines = SYNTH["odd_operands"]
    path = tmp_path / "x.lst"
    path.write_text("\n".join(lines) + "\n")
    monkeypatch.setenv("MSTAR_LISTING_CORE", "rust")
    assert_same(PyListing(lines), T.Listing.read(path))
    assert_same(PyListing(lines), T.Listing(iter(lines)))
    assert T.Listing.read(path).ops[-1:] == PyListing(lines).ops[-1:] and len(T.Listing.read(path).ops[1:3]) == 2
    with pytest.raises(IndexError):
        T.Listing.read(path).ops[10 ** 6]


# ---- the switch -------------------------------------------------------------------------------------------------

def test_default_core_is_auto(monkeypatch):
    monkeypatch.delenv("MSTAR_LISTING_CORE", raising=False)
    want = "rust" if T._NATIVE_ERROR is None else "python"
    assert T.listing_core() == want and T.Listing(["1: addi r1,r2"]).core == want


def test_bad_value_is_an_error(monkeypatch):
    monkeypatch.setenv("MSTAR_LISTING_CORE", "fast")
    with pytest.raises(ValueError, match="python\\|rust\\|auto"):
        T.listing_core()


def test_rust_without_the_module_raises_and_auto_falls_back(monkeypatch):
    monkeypatch.setattr(T, "_native", None)
    monkeypatch.setenv("MSTAR_LISTING_CORE", "rust")
    with pytest.raises(ImportError, match="mstar_native is not importable"):
        T.Listing(["1: addi r1,r2"])
    monkeypatch.setenv("MSTAR_LISTING_CORE", "auto")
    assert T.Listing(["1: addi r1,r2"]).core == "python"


@rust
def test_auto_uses_rust_when_built(monkeypatch):
    monkeypatch.setenv("MSTAR_LISTING_CORE", "auto")
    assert T.Listing(["1: addi r1,r2"]).core == "rust"


# ---- real listings in full and end to end (slow) -----------------------------------------------------------------

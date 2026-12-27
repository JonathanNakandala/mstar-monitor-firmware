"""The shared image reader (Rust crate `mstar-image` through `mstar_native`) against the Python reference.

Reference: `mstarfw.core._pycontainers`. Compared: the golden rows
(`emulator-rs/crates/mstar-image/tests/golden/layout.tsv`, also read by `cargo test -p mstar-image`) and every image in
firmware-library/ when you have supplied it, a mutation corpus on a synthetic image, the second-slot word, the facade
switch, and the independence of `mstarfw.build.verify`. Only offsets, lengths and ids are read or compared; no partition
content is looked at. Skips when `mstar_native` lacks the image functions.
"""

import ast
import hashlib
import random
import struct
from pathlib import Path

import pytest

from mstarfw import synthetic
from mstarfw.core import _pycontainers as py
from mstarfw.core import containers
from mstarfw.core.errors import BoundsError, FormatError

core = pytest.importorskip("mstar_native", reason="mstar_native not built (see mstar-py/README.md)")
native = core._core
if not hasattr(native, "locate_image"):
    pytest.skip("mstar_native was built without the image functions", allow_module_level=True)

REPO = Path(__file__).resolve().parent.parent
GOLDEN = REPO / "emulator-rs/crates/mstar-image/tests/golden/layout.tsv"
RUST = {"MSTAR_IMAGE_CORE": "rust"}
PYTHON = {"MSTAR_IMAGE_CORE": "python"}
REFERENCE_LOCATE = py._locate_py


@pytest.fixture
def cores():
    """Select a core for the facade for one test and restore the environment's choice after it."""
    def use(environ):
        return containers.reselect(environ)
    yield use
    containers.reselect()


def images() -> list[Path]:
    return [p for p in sorted(REPO.glob("firmware-library/**/*.bin")) if p.is_file()]


def outcome(fn, *args):
    """('ok', value) or ('err', class name, text): what a caller can see."""
    try:
        return "ok", fn(*args)
    except Exception as exc:  # noqa: BLE001
        return "err", type(exc).__name__, str(exc)


def facade_locate(data):
    return containers._locate(data)


def as_tuples(result):
    """Normalise a locate result: ('ok', (table_at, prefix, at, desc tuple, [entry tuples]))."""
    if result[0] == "err":
        return result
    table_at, prefix, at, desc, entries = result[1]
    return "ok", (table_at, prefix, at, tuple(desc), [(e[0], e[1], e[2], e[3]) if isinstance(e, tuple) else
                                                      (e.ident, e.address, e.length, e.flags) for e in entries])


def same_everywhere(data, what=""):
    """The Python reference, the Python facade path and the native facade path agree on `data`."""
    want = as_tuples(outcome(REFERENCE_LOCATE, data))
    for name, environ in (("python", PYTHON), ("rust", RUST)):
        containers.reselect(environ)
        try:
            got = as_tuples(outcome(facade_locate, data))
        finally:
            containers.reselect()
        assert got == want, f"{what}: {name} core {got!r} != reference {want!r}"
    return want


# --- golden file and every local image ------------------------------------------------------------------------------

def golden_rows():
    rows = []
    for line in GOLDEN.read_text().splitlines():
        if line and not line.startswith("#"):
            rows.append(line.split("\t", 3))
    return rows


def render(result) -> str:
    if result[0] == "err":
        return f"err\t{result[1]}\t{result[2]}"
    table_at, prefix, at, desc, entries = result[1]
    return "\t".join(["ok", str(table_at), str(prefix), str(at), ",".join(f"{w:08x}" for w in desc),
                      ",".join(f"{i:04x}:{a:x}:{n:x}:{f:x}" for i, a, n, f in entries)])


def test_golden_rows_native_and_python_agree():
    n = 0
    for path, size, sha8, expected in golden_rows():
        f = REPO / path
        if not f.is_file():
            continue
        data = f.read_bytes()
        if str(len(data)) != size or hashlib.sha256(data).digest()[:8].hex() != sha8:
            continue
        assert render(same_everywhere(data, path)) == expected, path
        n += 1
    if not n:
        pytest.skip("no image of the golden rows is present in firmware-library/")


@pytest.mark.parametrize("path", images(), ids=lambda p: str(p.relative_to(REPO))[-60:])
def test_every_local_image_identical(path):
    data = path.read_bytes()
    result = same_everywhere(data, path.name)
    if result[0] == "ok":
        table_at, prefix, at, desc, entries = result[1]
        assert prefix == table_at - 0x2000 and at < prefix and len(entries) >= 1
        # the second-slot word agrees with the Python field the flash tool reads
        assert native.second_slot_word(data, at) == struct.unpack_from("<I", data, at + 0x18)[0]


# --- mutation corpus ---------------------------------------------------------------------------------------------------

def reference_image() -> bytes:
    return synthetic.build_image()


def test_parse_image_describe_identical(cores):
    data = reference_image()
    want = py.describe(py.parse_image(data))
    for environ in (PYTHON, RUST):
        cores(environ)
        assert containers.describe(containers.parse_image(data)) == want


def test_mutation_corpus():
    full = reference_image()
    table_at, prefix, at, desc, entries = REFERENCE_LOCATE(full)
    data = bytearray(full[: prefix + 0x3801])  # short: the table is the last thing in it, so a damaged count leaves the buffer
    data[at + 12 : at + 16] = struct.pack("<I", len(data))
    assert REFERENCE_LOCATE(bytes(data))[0] == table_at
    outcomes = []

    def mutate(label, edit, cut=None):
        d = bytearray(data)
        edit(d)
        if cut is not None and cut > prefix + 0x3800:
            d[at + 12 : at + 16] = struct.pack("<I", cut)  # the end field fits the cut image, so the table reads are reached
        outcomes.append((label, same_everywhere(bytes(d if cut is None else d[:cut]), label)))

    def put(off, raw):
        return lambda d: d.__setitem__(slice(off, off + len(raw)), raw)

    mutate("baseline", lambda d: None)
    mutate("magic byte flipped", lambda d: d.__setitem__(table_at, d[table_at] ^ 1))
    mutate("magic only near the start", lambda d: (d.__setitem__(table_at, d[table_at] ^ 1),
                                                   d.__setitem__(slice(0x1000, 0x1008), py.TABLE_MAGIC)))
    mutate("magic copy before the table", put(0x20, py.TABLE_MAGIC))
    mutate("descriptor load word flipped", lambda d: d.__setitem__(at + 4, d[at + 4] ^ 1))
    mutate("descriptor prefix word flipped", lambda d: d.__setitem__(at, d[at] ^ 1))
    pattern = bytes(data[at : at + 8])
    mutate("descriptor moved to an odd offset", lambda d: (d.__setitem__(slice(at, at + 8), bytes(8)),
                                                          d.__setitem__(slice(0x9001, 0x9009), pattern)))
    mutate("descriptor moved to an aligned offset", lambda d: (d.__setitem__(slice(at, at + 8), bytes(8)),
                                                              d.__setitem__(slice(0x9000, 0x9008), pattern)))
    mutate("odd copy before the real one", put(0x5001, pattern))
    for end in (0, prefix + 0x3800, prefix + 0x3801, len(data), len(data) + 1, 0xFFFFFFFF):
        mutate(f"end field {end:#x}", put(at + 12, struct.pack("<I", end)))
    for count in (0, 1, 2, 12, 200, 0x200, 0x201, 0xFFFF):
        mutate(f"count {count}", put(table_at + 12, struct.pack(">H", count)))
    for cut in (table_at + 11, table_at + 12, table_at + 13, table_at + 14, table_at + 14 + 11 * 5 + 3, table_at + 14 + 11 * 11, len(data) - 1):
        mutate(f"truncated at table+{cut - table_at}", lambda d: None, cut=cut)
    for cut in (at + 47, at + 48):
        mutate(f"descriptor cut {cut - at}", lambda d: None, cut=cut)
    mutate("second slot garbage", put(at + 0x18, b"\xde\xad\xbe\xef"))
    kinds = {o[1][0] if o[1][0] == "err" else "ok" for o in outcomes}
    assert kinds == {"ok", "err"}
    texts = {o[1][2] for o in outcomes if o[1][0] == "err"}
    assert {"descriptor end is out of range", "empty partition table", "image descriptor not found",
            "partition table too close to the start"} <= texts
    assert any("leaves the" in t for t in texts)
    assert any("magic" in t for t in texts)


def test_random_head_mutations():
    full = reference_image()
    _, prefix, at, _, _ = REFERENCE_LOCATE(full)
    table_at = prefix + 0x2000
    data = full[: prefix + 0x3801]
    rng = random.Random("image")
    regions = [(at, at + 48), (table_at, table_at + 14 + 11 * 11), (table_at + 12, table_at + 14)]
    kinds = set()
    for trial in range(400):
        d = bytearray(data)
        d[at + 12 : at + 16] = struct.pack("<I", len(d))  # the end field must fit the shortened image to get past it
        for _ in range(rng.randint(1, 3)):
            lo, hi = rng.choice(regions)
            d[rng.randrange(lo, hi)] = rng.randrange(256)
        if rng.random() < 0.3:
            d = d[: rng.randrange(table_at, len(d) + 1)]
        res = same_everywhere(bytes(d), f"trial {trial}")
        kinds.add(res[0] if res[0] == "ok" else res[2])
    assert "ok" in kinds and len(kinds) >= 3


def test_helpers_agree_on_odd_arguments(cores):
    data = reference_image()[:0x20000]
    for environ in (PYTHON, RUST):
        cores(environ)
        assert outcome(containers.find_descriptor, data, -1) == outcome(py.find_descriptor, data, -1)
        assert outcome(containers.find_descriptor, data, 1 << 33) == outcome(py.find_descriptor, data, 1 << 33)
        assert outcome(containers.descriptor_words, data, -4, 2) == ("err", "BoundsError", "read of 8 bytes at -0x4 leaves the 0x20000-byte buffer")
        assert outcome(containers.descriptor_words, data, 0x1FFF8, 4) == (
            "err", "BoundsError", "read of 16 bytes at 0x1fff8 leaves the 0x20000-byte buffer")
        assert outcome(containers.partition_entries, data, 0x20000) == ("err", "BoundsError", "read of 2 bytes at 0x2000c leaves the 0x20000-byte buffer")


# --- the facade -----------------------------------------------------------------------------------------------------

def test_facade_switch_semantics(cores):
    assert cores({"MSTAR_IMAGE_CORE": "python"}) == {"table": "python", "descriptor": "python"}
    assert cores({"MSTAR_IMAGE_CORE": "rust"}) == {"table": "rust", "descriptor": "rust"}
    assert cores({"MSTAR_IMAGE_CORE": "rust", "MSTAR_IMAGE_CORE_TABLE": "python"}) == {"table": "python", "descriptor": "rust"}
    assert cores({"MSTAR_IMAGE_CORE_DESCRIPTOR": "python"}) == {"table": "rust", "descriptor": "python"}
    with pytest.raises(ValueError, match="must be one of"):
        cores({"MSTAR_IMAGE_CORE": "fast"})


def test_rust_without_the_module_raises_and_auto_falls_back(cores, monkeypatch):
    monkeypatch.setattr(containers, "_native", None)
    monkeypatch.setattr(containers, "_NATIVE_ERROR", "ImportError: simulated")
    with pytest.raises(ImportError, match="simulated"):
        cores({"MSTAR_IMAGE_CORE": "rust"})
    assert cores({"MSTAR_IMAGE_CORE": "auto"}) == {"table": "python", "descriptor": "python"}
    assert cores({}) == {"table": "python", "descriptor": "python"}


def test_native_errors_map_to_the_same_exception_classes(cores):
    cores(RUST)
    with pytest.raises(FormatError, match="magic"):
        containers.find_table(b"\0" * 64)
    with pytest.raises(BoundsError):
        containers.descriptor_words(b"\0" * 8, 0, 12)
    assert not isinstance(FormatError("x"), BoundsError)


def test_verify_never_uses_the_shared_image_core():
    from mstarfw.build import verify  # noqa: PLC0415

    tree = ast.parse(Path(verify.__file__).read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            imported |= {f"{node.module}.{a.name}" for a in node.names}
    assert not {m for m in imported if "containers" in m or "mstar_native" in m or "_pychecksums" in m}, imported

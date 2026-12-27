"""The protected-domains data wired into the tools, and the tests that keep it honest.

HDCP modification has no benefit and is never allowed (no flag, no approval). Dangerous domains (backlight power, FALD
drive, power sequencing, panel timing) are refused unless a row of your settings catalogue says YES with an approval id. No
catalogue is shipped, so the default is a refusal.

Offline and static. Real images, when you have supplied them, are read from firmware-library/ into memory only; a byte of a
protected range is flipped in a COPY and compared for equality, never printed, hashed, written or stored. Nothing here opens
a device.
"""

import copy
import hashlib
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
from mstarfw import protected, synthetic
from mstarfw.build import assemble as asm
from mstarfw.build import fields, manifest as man
from mstarfw.build import pin as pinmod
from mstarfw.core.errors import FormatError, RefusedError
from mstarfw.image import boardfiles, layout, patchfile, preflight

DATA = REPO / "mstarfw/src/mstarfw/data/protected_domains"
GOLDEN = REPO / "tests/golden/protected_domains/ranges.txt"
LIBRARY = REPO / "firmware-library"
FAMILIES = protected.family_names()
RIU_EXPECTED = {(0x103300, 0x103400), (0x100E80, 0x100E81), (0x100544, 0x100545), (0x10054C, 0x10054D)}
RELEASES = {f"REL-{n}" for n in range(1, 10)}
NON_AEON = {"dell-xps2720"}  # a raw 8051 image family: no AEON register map, no partition table, whole image protected
RELEASED_HDCP_RANGES = {("lg-28mq780", "0827"), ("samsung-odyssey-g5", "0816"), ("samsung-odyssey-g5", "0826"),  # read-side release, domain stays hdcp
                              *((f, i) for f in ("ktc-m27p20p", "cooler-master-gp27u", "dough-spectrum-one") for i in ("0817", "0827")),
                              *((f, "010f") for f in ("ktc-m27p20p", "cooler-master-gp27u", "dough-spectrum-one"))}  # input chip firmware
HDCP_IDS = {0x109, 0x10A, 0x10F, 0x816, 0x817, 0x826, 0x827}


def _raw(family: str) -> dict:
    return json.loads((DATA / f"{family}.json").read_text(encoding="utf-8"))


def _test_catalogue(*rows: str, firmware: str = "dell-up2718q") -> dict:
    """A stand-in for the YES rows of a catalogue: reason names a knowledge entry and an approval id."""
    return {r: {"row_id": r, "firmware": firmware, "safe_to_patch": "YES", "evidence": "[C]",
                "reason": f"KE-TEST-1 and approval OX8-TEST-{r} (test fixture)"} for r in rows}


def _approval(row: str) -> tuple[str, str]:
    return (row, f"OX8-TEST-{row}")


# --------------------------------------------------------------------------------------------- images


DELL_UPDATE_SHA256 = "8c11000b63e1d23f41dd157861a0badad027c684b76c652332e1f0f918079fa2"


def _library_images() -> dict[str, Path]:
    """sha256 -> path of every raw firmware file of the library catalogue that is present; the full Dell dump is not in it."""
    if not (LIBRARY / "catalog.json").is_file():
        return {}
    cat = json.loads((LIBRARY / "catalog.json").read_text(encoding="utf-8"))
    out = {}
    for r in cat["images"]:
        places = [LIBRARY / p for p in [(r.get("library") or {}).get("path")] if p]  # after `library organise --write`
        if r.get("sha256") == DELL_UPDATE_SHA256:  # after `library scan --write`, under any name
            places += [LIBRARY.parent / x["path"] for x in r.get("locations", ()) if x.get("path")]
        for p in places:
            if p.suffix in (".bin", ".dat") and "sha256" in r and p.is_file():
                out.setdefault(r["sha256"], p)
    return out


def _all_image_paths() -> list[Path]:
    paths = {p: None for p in _library_images().values()}
    return sorted(paths)


def _read(path: Path) -> bytes:
    data = path.read_bytes()
    if data.startswith(b"version https://git-lfs"):
        pytest.skip(f"{path.name}: Git LFS pointer")
    return data


_CACHE: dict[str, bytes] = {}


def _listed_bytes(sha: str) -> bytes | None:
    lib = _library_images()
    if sha not in lib:
        return None
    if sha not in _CACHE:
        _CACHE[sha] = lib[sha].read_bytes()
    return _CACHE[sha]


def _flip(data: bytes, at: int) -> bytes:
    b = bytearray(data)
    b[at] ^= 0xFF
    return bytes(b)


def _app_of(data: bytes) -> bytes:
    from mstarfw.image.model import FirmwareImage

    return FirmwareImage.parse(data).app.content


# --------------------------------------------------------------------------------------------- loader and data


def test_every_family_loads_and_validates():
    assert len(FAMILIES) == 11
    for f in FAMILIES:
        d = protected.load(f)
        assert d.family == f and d.partition_ids
        assert d.family_ranges, f


def test_schema_and_range_errors_are_refused():
    doc = _raw("hp-u28")
    for bad in (dict(doc, schema="x/1"), dict(doc, family=3)):
        with pytest.raises(FormatError):
            protected.parse(bad)
    d = copy.deepcopy(doc)
    d["images"][0]["ranges"][0]["end"] = d["images"][0]["ranges"][0]["start"]
    with pytest.raises(FormatError, match="empty or inverted"):
        protected.parse(d)
    d = copy.deepcopy(doc)
    d["images"][0]["ranges"][0]["sha256_16"] = "0" * 16
    with pytest.raises(FormatError, match="never hashed"):
        protected.parse(d)
    d = copy.deepcopy(doc)
    d["images"][0]["ranges"][0]["reason"] = "a" * 40
    with pytest.raises(FormatError, match="33 or more hex"):
        protected.parse(d)
    with pytest.raises(FormatError):
        protected.load("no-such-family")


def test_package_data_is_shipped():
    from importlib import resources

    names = sorted(p.name for p in resources.files("mstarfw").joinpath("data/protected_domains").iterdir() if p.name.endswith(".json"))
    assert names == sorted(f"{f}.json" for f in FAMILIES)
    py = (REPO / "mstarfw/pyproject.toml").read_text(encoding="utf-8")
    assert 'packages = [{ include = "mstarfw", from = "src" }]' in py  # the whole package tree, data included, ships


def test_open_ended_range_is_protected_to_the_end_of_its_space():
    r = next(x for x in protected.load("dell-up2718q").family_ranges if x.id == "hdcp-mailbox-send")
    assert r.end is not None  # resolved from the function index
    open_ended = protected.Range("t", None, "hdcp", "image", "flash", "x", 0x100, None, "reason")
    assert open_ended.span(0x1000) == (0x100, 0x1000) and open_ended.protected_from_start
    ktc = next(x for x in protected.load("ktc-m27p20p").family_ranges if x.id == "grid buffers")
    assert ktc.end is None  # unresolved function extent: protected from start


# --------------------------------------------------------------------------------------------- hashes


def test_hdcp_ranges_never_carry_a_hash_and_say_so():
    n = 0
    for f in FAMILIES:
        raw = _raw(f)
        every = [r for im in raw["images"] for r in im["ranges"] + im.get("dangerous", [])] + raw["family_ranges"] + raw["dangerous_family_ranges"]
        for r in every:
            if r["domain"] == "hdcp":
                n += 1
                assert r.get("sha256_16") is None, (f, r.get("id"))
                if r["kind"] != "register" and "hash_status" in r:
                    assert r["hash_status"] == "withheld-by-policy", (f, r.get("id"))
        assert "never hashed" in raw["hash_note"] and "null" in raw["hash_note"]
    assert n > 100


def test_dangerous_hashes_match_the_library_images():
    """A wrong layout assumption (or an app-offset/run-time-address mix-up) shows up here: every filled hash is recomputed
    from the inflated application of its library image and must match; a bounded dangerous range of a library image must have one."""
    checked = 0
    for f in FAMILIES:
        raw = _raw(f)
        singles = raw["images"][0]["image_sha256"] if len(raw["images"]) == 1 else None
        groups = [(im["image_sha256"], im.get("dangerous", [])) for im in raw["images"]]
        groups.append((singles, [r for r in raw["dangerous_family_ranges"]]))
        for sha, rs in groups:
            data = _listed_bytes(sha) if sha else None
            for r in rs:
                if r["domain"] != "dangerous" or r.get("end") is None:
                    continue
                if data is None:
                    continue
                shift = protected.APP_BASE if r["space"] == "ap-code" else 0
                s, e = int(r["start"], 16) - shift, int(r["end"], 16) - shift
                got = hashlib.sha256(_app_of(data)[s:e]).hexdigest()[:16]
                assert r.get("sha256_16") == got, (f, r["id"])
                checked += 1
    if not checked:
        pytest.skip("no listed image is present in firmware-library/")


def _misplaced(raw: dict, prefix_entry: str | None) -> list[str]:
    """The `ap-code` ranges of a family whose program does not load where the guard counts from. `prefix_entry`: `boot.prefix`
    of its board file, the load address + 0x100."""
    ranges = [r for im in raw["images"] for r in (*im["ranges"], *im.get("dangerous", []))] + raw["family_ranges"] + raw["dangerous_family_ranges"]
    fits = prefix_entry is not None and int(prefix_entry, 16) - 0x100 + 0x3800 == protected.APP_BASE
    return [] if fits else [r["id"] for r in ranges if r["space"] == "ap-code"]


def test_run_time_ranges_only_where_the_program_loads_at_the_guards_address():
    """The guard places `ap-code` ranges with one fixed address. For a program that loads elsewhere they would protect other bytes."""
    boards = boardfiles.load(REPO).emu
    entry = {f: boards[f].merged["boot"]["prefix"] if f in boards else None for f in FAMILIES}
    assert entry["dell-s718ql"] == "0x180100" and entry["dell-up2718q"] == "0x200100"
    assert {f: _misplaced(_raw(f), entry[f]) for f in FAMILIES} == {f: [] for f in FAMILIES}
    raw = _raw("dell-s718ql")
    raw["dangerous_family_ranges"] = [{"id": "x", "space": "ap-code"}]
    assert _misplaced(raw, entry["dell-s718ql"]) == ["x"] and _misplaced(raw, None) == ["x"] and not _misplaced(raw, "0x200100")
    assert any(r["space"] == "ap-code" for r in _raw("dell-up2718q")["dangerous_family_ranges"] + _raw("dell-up2718q")["family_ranges"])


# --------------------------------------------------------------------------------------------- canary


def test_no_long_hex_run_outside_declared_hash_fields():
    problems = []
    for f in sorted(DATA.glob("*.json")):
        cc_problems = []
        protected._walk_canary(json.loads(f.read_text(encoding="utf-8")), f.name + ":", cc_problems)
        problems += cc_problems
    assert problems == []
    # the canary itself works: 33 hex characters in a reason, or a 64-hex string in a non-hash field, is caught
    doc = _raw("hp-u28")
    doc["policy"] += " " + "ab" * 17
    out: list[str] = []
    protected._walk_canary(doc, "t:", out)
    assert len(out) == 1
    out.clear()
    doc = _raw("hp-u28")
    doc["images"][0]["name"] = "0123456789abcdef" * 4
    protected._walk_canary(doc, "t:", out)
    assert len(out) == 1
    # messages the guard prints carry offsets and ids only
    v = protected.check_change(synthetic.build_image(), _flip(synthetic.build_image(), _entry(synthetic.build_image(), 0x109).address + 5))
    assert not v.ok and not protected.HEX33.search(v.message())


def _entry(data: bytes, ident: int):
    return next(e for e in layout.scan(data).entries if e.ident == ident)


# --------------------------------------------------------------------------------------------- catalogue


def test_approval_validation_rules():
    cat = _test_catalogue("DELL-015")
    ok = protected.Approval("DELL-015", "OX8-TEST-DELL-015")
    assert protected.approval_problem(ok, cat, "dell-up2718q") is None
    cases = [
        (protected.Approval("DELL-015", "not-an-id"), cat, "approval id"),
        (protected.Approval("DELL-999", "OX8-TEST-1"), cat, "does not exist"),
        (ok, cat, "belongs to"),  # wrong family below
        (ok, {"DELL-015": {**cat["DELL-015"], "safe_to_patch": "NO"}}, "safe_to_patch"),
        (ok, {"DELL-015": {**cat["DELL-015"], "evidence": "[I]"}}, "evidence"),
        (ok, {"DELL-015": {**cat["DELL-015"], "reason": "KE-TEST-1 only"}}, "does not name approval"),
        (ok, {"DELL-015": {**cat["DELL-015"], "reason": "approval OX8-TEST-DELL-015 only"}}, "no knowledge entry"),
    ]
    for a, c, word in cases:
        fam = "ktc-m27p20p" if word == "belongs to" else "dell-up2718q"
        assert word in protected.approval_problem(a, c, fam), word
    with pytest.raises(FormatError):
        protected.Approval.parse_all([{"row": "x"}])


# --------------------------------------------------------------------------------------------- snapshot, world and mutation


def _snapshot(doc: dict) -> list[str]:
    fam = doc["family"]
    out = [f"{fam}|*|rule|ids|{','.join(doc['partition_id_rule']['hdcp_ids'])}"]

    def line(img, r):
        return f"{fam}|{img}|{r['domain']}|{r['space']}|{r.get('id', r.get('role'))}|{r.get('start')}|{r.get('end')}|{r.get('catalogue_row')}|{','.join(r.get('banks', []))}"

    for im in doc["images"]:
        out += [line(im["name"], r) for r in im["ranges"] + im.get("dangerous", [])]
    out += [line("*", r) for r in doc["family_ranges"] + doc["dangerous_family_ranges"]]
    return out


def _world_problems(doc: dict) -> list[str]:
    """What the images that are present and the pinned register list say about the data: flash partitions equal the partition
    table, registers are the four documented ones plus whole unmapped banks."""
    out = []
    fam = doc["family"]
    for im in doc["images"]:
        data = _listed_bytes(im["image_sha256"]) if im.get("image_sha256") else None
        if data is None:
            continue
        table = {(e.ident, e.address, e.length) for e in layout.scan(data).entries}
        for r in im["ranges"]:
            if r["kind"] == "partition":
                if (int(r["id"], 16), int(r["start"], 16), int(r["end"], 16) - int(r["start"], 16)) not in table:
                    out.append(f"{fam}/{im['name']}: partition {r['id']} is not in the partition table")
                elif r.get("length") != int(r["end"], 16) - int(r["start"], 16):
                    out.append(f"{fam}/{im['name']}: partition {r['id']} length field")
            elif r["domain"] == "hdcp" and r["kind"] == "image":
                if r.get("margin") is not None and (int(r["discovered_start"], 16) - r["margin"] != int(r["start"], 16)
                                                    or int(r["discovered_end"], 16) + r["margin"] != int(r["end"], 16)):
                    out.append(f"{fam}/{im['name']}: key range {r['id']} is not the discovered range plus its margin")
    regs = {(int(r["start"], 16), int(r["end"], 16)) for r in doc["family_ranges"] if r["kind"] == "register" and r.get("start")}
    if regs != RIU_EXPECTED and fam not in NON_AEON:
        out.append(f"{fam}: register ranges {sorted(regs)}")
    for r in doc["family_ranges"]:
        if r["kind"] == "register" and r.get("start") is None and r.get("banks") != ["0x1702", "0x1730"]:
            out.append(f"{fam}: the unresolved HDCP engine entry must name its banks")
    return out


def _problems(doc: dict) -> list[str]:
    want = [x for x in GOLDEN.read_text(encoding="utf-8").splitlines() if x.startswith(doc["family"] + "|")]
    got = _snapshot(doc)
    diff = sorted(set(want) ^ set(got))
    return [f"snapshot: {d}" for d in diff] + _world_problems(doc)


def test_snapshot_pins_every_range():
    """The review snapshot (tests/golden/protected_domains/ranges.txt) pins every id, offset, length and catalogue row. Moving or
    shrinking an entry is a deliberate edit: rerun with UPDATE_GOLDEN=protected after the world checks below pass."""
    lines = sorted(x for f in FAMILIES for x in _snapshot(_raw(f)))
    import os

    if os.environ.get("UPDATE_GOLDEN") == "protected":
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert GOLDEN.read_text(encoding="utf-8").splitlines() == lines


@pytest.mark.parametrize("family", FAMILIES)
def test_world_matches_the_data(family):
    assert _world_problems(_raw(family)) == []


def _every_range_path(doc: dict):
    for i, im in enumerate(doc["images"]):
        for key in ("ranges", "dangerous"):
            for j in range(len(im.get(key, []))):
                yield ("images", i, key, j)
    for key in ("family_ranges", "dangerous_family_ranges"):
        for j in range(len(doc[key])):
            yield (key, j)


def _get(doc: dict, path: tuple) -> dict:
    node = doc
    for p in path:
        node = node[p]
    return node


@pytest.mark.parametrize("family", FAMILIES)
def test_mutation_every_entry_move_or_shrink_is_caught(family):
    doc = _raw(family)
    assert _problems(doc) == []
    n = 0
    for path in _every_range_path(doc):
        for how in ("move", "shrink"):
            m = copy.deepcopy(doc)
            r = _get(m, path)
            if how == "move" and r.get("start") is not None:
                r["start"] = hex(int(r["start"], 16) + 0x10)
                if r.get("end") is not None:
                    r["end"] = hex(int(r["end"], 16) + 0x10)
            elif r.get("end") is not None:
                r["end"] = hex(int(r["end"], 16) - 1)
            elif r.get("start") is not None:
                r["start"] = hex(int(r["start"], 16) + 1)
            elif r.get("banks"):
                r["banks"] = r["banks"][:-1]
            else:
                continue
            n += 1
            assert _problems(m), f"{family} {path} {how}: not caught"
    m = copy.deepcopy(doc)
    m["partition_id_rule"]["hdcp_ids"] = m["partition_id_rule"]["hdcp_ids"][:-1]
    assert _problems(m)  # the id rule itself is pinned
    assert n > 8 or family in NON_AEON


def test_world_witness_alone_catches_a_moved_partition():
    """Where the image exists the partition table is the witness, independent of the snapshot."""
    doc = _raw("dell-up2718q")
    doc["images"] = [im for im in doc["images"] if im["image_sha256"] and _listed_bytes(im["image_sha256"])]
    if not doc["images"]:
        pytest.skip("the Dell update image is absent")
    doc["images"][0]["ranges"][0]["start"] = hex(int(doc["images"][0]["ranges"][0]["start"], 16) + 8)
    assert any("not in the partition table" in p for p in _world_problems(doc))


# --------------------------------------------------------------------------------------------- matrix over every image


def _matrix_ids():
    return [p.name if p.parent == REPO else f"{p.parent.name}/{p.name}" for p in _all_image_paths()]


@pytest.mark.parametrize("path", _all_image_paths(), ids=_matrix_ids())
def test_matrix_one_expectation_per_image(path):
    """Per image, one expectation from the data. Listed image: the hdcp partition ranges equal the partition-id-rule entries of the
    table, a flipped byte in each protected range is refused with its id, a flipped byte in unprotected payload is not. Unlisted
    MStar image: the partition-id rule alone refuses a change to a key or Secure R2 partition. Not an MStar image: nothing to protect,
    nothing refused."""
    data = _read(path)
    sha = hashlib.sha256(data).hexdigest()
    lay = layout.scan(data)
    ident = protected.find_image(sha)
    clean = protected.check_change(data, data)
    assert clean.ok and not clean.refused and not clean.unapproved, path.name
    ids = protected.hdcp_partition_ids()
    entries = [e for e in lay.entries]
    if not entries and ident is not None:
        # a listed image without a partition table: only a raw non-AEON image, and then every byte is protected
        fam, im = ident
        assert fam.family in NON_AEON, "a listed AEON image must have a readable partition table"
        assert clean.basis == "image" and clean.family == fam.family
        whole = [r for r in im.ranges if r.domain == "hdcp" and r.space == "flash" and (r.start, r.end) == (0, len(data))]
        assert whole, path.name
        for at in (0, len(data) // 2, len(data) - 1):
            v = protected.check_change(data, _flip(data, at))
            assert not v.ok and any(f.range_id == whole[0].id and f.domain == "hdcp" for f in v.refused), (path.name, at)
        v = protected.check_change(data, _flip(data, 0), approvals=[(whole[0].catalogue_row, "OX8-TEST-1")],
                                   catalogue=_test_catalogue(whole[0].catalogue_row, firmware=fam.family))
        assert v.refused and not v.ok
        return
    if not entries:
        return
    rule_entries = [e for e in entries if e.ident in ids]
    if ident is not None:
        fam, im = ident
        assert clean.basis == "image" and clean.family == fam.family
        listed = {(int(r.id, 16), r.start, r.end - r.start) for r in im.ranges if r.kind == "partition"}
        actual = {(e.ident, e.address, e.length) for e in rule_entries if e.ident in fam.partition_ids}
        assert listed == actual, f"{path.name}: hdcp partitions listed differ from the table"
        assert all(r.end <= len(data) for r in im.ranges if r.space == "flash")
        for r in [r for r in im.ranges + fam.family_ranges if r.domain == "hdcp" and r.space == "flash"]:
            v = protected.check_change(data, _flip(data, r.start + (r.end - r.start) // 2))
            assert not v.ok and any(f.range_id == r.id and f.domain == "hdcp" for f in v.refused), (path.name, r.id)
        # approvals never unlock hdcp, even a perfectly valid-looking YES row
        r0 = next(r for r in im.ranges if r.domain == "hdcp" and r.space == "flash")
        v = protected.check_change(data, _flip(data, r0.start), approvals=[(r0.catalogue_row, "OX8-TEST-1")],
                                   catalogue=_test_catalogue(r0.catalogue_row, firmware=fam.family))
        assert v.refused and not v.ok
    else:
        assert clean.basis == "rule" and clean.family is None
    for e in rule_entries:
        if e.length:
            v = protected.check_change(data, _flip(data, e.address + e.length // 2))
            assert not v.ok and v.refused, (path.name, f"{e.ident:04x}")
    plain = next((e for e in entries if e.ident not in ids and e.ident != 0xD000 and e.length > 16), None)
    if plain is not None and ident is None:
        assert protected.check_change(data, _flip(data, plain.address + plain.length // 2)).ok, (path.name, f"{plain.ident:04x}")


def test_matrix_covers_every_listed_image_that_is_present():
    shas = {hashlib.sha256(p.read_bytes()).hexdigest() for p in _all_image_paths() if p.stat().st_size < 40_000_000}
    listed = {im.sha256 for d in protected.load_all() for im in d.images if im.sha256}
    present = set(_library_images())
    assert listed & present == listed & shas


# --------------------------------------------------------------------------------------------- dangerous domains on a real image


@pytest.fixture(scope="module")
def dell_stock():
    for sha in (DELL_UPDATE_SHA256,):
        data = _listed_bytes(sha)
        if data is not None and not data.startswith(b"version https://git-lfs"):
            return data
    pytest.skip("the Dell update image is absent")


def _app_span(r: protected.Range) -> tuple[int, int]:
    s = (r.start or 0) - (protected.APP_BASE if r.space == "ap-code" else 0)
    return s, s + 1


def test_dangerous_range_is_refused_unless_a_valid_approval_names_its_row(dell_stock):
    d = protected.load("dell-up2718q")
    fald = next(r for r in d.images[0].ranges if r.domain == "dangerous")
    assert fald.id == "fald-config-struct" and fald.catalogue_row == "DELL-015"
    span = [_app_span(fald)]
    v = protected.check_change(dell_stock, None, app_spans=span)
    assert v.unapproved and not v.ok and "DELL-015" in v.message()
    shipped = protected.load_catalogue()
    if shipped:
        assert protected.check_change(dell_stock, None, app_spans=span, approvals=[_approval("DELL-015")], catalogue=shipped).unapproved
    good = _test_catalogue("DELL-015")
    ok = protected.check_change(dell_stock, None, app_spans=span, approvals=[_approval("DELL-015")], catalogue=good)
    assert ok.ok and ok.approved and ok.approved[0].range_id == "fald-config-struct"
    other = protected.check_change(dell_stock, None, app_spans=span, approvals=[_approval("DELL-016")], catalogue=_test_catalogue("DELL-016"))
    assert other.unapproved  # an approval for another row does not cover this change
    no = {"DELL-015": {**good["DELL-015"], "safe_to_patch": "NO"}}
    assert protected.check_change(dell_stock, None, app_spans=span, approvals=[_approval("DELL-015")], catalogue=no).unapproved
    with pytest.raises(RefusedError, match="^refused:protected-domain"):
        protected.enforce(dell_stock, None, app_spans=span)


def test_hdcp_application_code_is_refused_with_every_possible_approval(dell_stock):
    d = protected.load("dell-up2718q")
    code = [r for r in d.family_ranges if r.domain == "hdcp" and r.space == "ap-code"]
    assert len(code) == 6 and all(r.end is not None for r in code)
    rows = sorted({r.catalogue_row for r in code})
    for r in code:
        v = protected.check_change(dell_stock, None, app_spans=[_app_span(r)], approvals=[_approval(x) for x in rows],
                                   catalogue=_test_catalogue(*rows))
        assert v.refused and not v.ok, r.id
        assert "no override" in v.message()


def test_every_dangerous_range_of_every_listed_image_needs_its_row(dell_stock):
    n = 0
    for fam in protected.load_all():
        for im in fam.images:
            data = _listed_bytes(im.sha256) if im.sha256 else None
            if data is None:
                continue
            for r in [x for x in im.ranges + fam.family_ranges if x.domain == "dangerous" and x.space in protected.APP_SPACES]:
                v = protected.check_change(data, None, app_spans=[_app_span(r)])
                assert any(f.range_id == r.id for f in v.unapproved), (fam.family, r.id)
                n += 1
    assert n


# --------------------------------------------------------------------------------------------- build, pin, patch, preflight (synthetic images)


CANARY = bytes.fromhex("c3a1f00d5e77b9042d6e8a13") * 3


class _MemRef:
    def __init__(self, blob):
        self.blob, self.length = blob, len(blob)

    def write_into(self, buf, offset):
        buf[offset:offset + self.length] = self.blob


class _Store:
    """In-memory sealed store; `tamper` maps a region id's hash prefix to replacement bytes."""

    def __init__(self, image, tamper_at: int | None = None):
        from mstarfw.build import sealed

        self.blobs = {hashlib.sha256(image[r.start:r.end]).hexdigest(): image[r.start:r.end] for r in sealed.sealable(image)}
        self.tamper_at = tamper_at

    def ref(self, sha16):
        (blob,) = [b for h, b in self.blobs.items() if h.startswith(sha16)]
        if self.tamper_at is not None and len(blob) > self.tamper_at and CANARY in blob:
            blob = _flip(blob, self.tamper_at)
        return _MemRef(blob)


@pytest.fixture(scope="module")
def stock_synth():
    raw = synthetic.build_image(signature=True, raw_partitions={0x817: b"\x00" * 16 + CANARY + b"\x00" * 16, 0x827: b"\x00" * 64})
    return fields.apply(raw)


def test_build_refuses_a_changed_key_partition_always(stock_synth):
    doc = man.from_image(stock_synth, "synthetic-stock")
    ok = asm.assemble(doc, _Store(stock_synth), base=stock_synth)
    assert ok.problems == [] and ok.data == stock_synth
    at = 16 + 3
    bad = asm.assemble(doc, _Store(stock_synth, tamper_at=at), base=stock_synth)
    assert any(p.startswith("refused:protected-domain") and "0817" in p for p in bad.problems), bad.problems
    doc2 = {**doc, "approvals": [{"row": "DELL-034", "approval": "OX8-TEST-DELL-034"}]}
    still = asm.assemble(doc2, _Store(stock_synth, tamper_at=at), base=stock_synth, catalogue=_test_catalogue("DELL-034"))
    assert any(p.startswith("refused:protected-domain") for p in still.problems)  # no approval unlocks hdcp
    assert not protected.HEX33.search(" ".join(bad.problems))


def test_manifest_approvals_field_is_validated():
    doc = man.from_image(synthetic.build_image(), "x")
    assert man.validate({**doc, "approvals": [{"row": "DELL-015", "approval": "OX8-1"}]}) == []
    for bad in ("DELL-015", [{"row": "DELL-015"}], [{"row": "a", "approval": "b", "x": "c"}], [["a", "b"]]):
        assert any("approvals" in p for p in man.validate({**doc, "approvals": bad}))
    assert protected.approvals_of({"approvals": [{"row": "r", "approval": "OX8-1"}]}) == (protected.Approval("r", "OX8-1"),)


def test_pin_refuses_a_changed_protected_partition(stock_synth):
    for ident in (0x817, 0x109):
        e = _entry(stock_synth, ident)
        with pytest.raises(RefusedError, match="^refused:protected-domain"):
            pinmod.pin(_flip(stock_synth, e.address + 20), stock_synth, opt_in=True)
    # a change outside every protected range is not this guard's business
    plain = _entry(stock_synth, 0x810)
    try:
        pinmod.pin(_flip(stock_synth, plain.address + 40), stock_synth, opt_in=True)
    except Exception as e:  # noqa: BLE001
        assert "protected-domain" not in str(e)


def test_patch_files_carry_approvals_and_the_check_runs():
    text = (REPO / "mstarfw/patches/fald-fade-192-240.toml").read_text(encoding="utf-8")
    pf = patchfile.parse(text)
    assert pf.approvals == ()
    with_ap = patchfile.parse(text + '\n[[approval]]\nrow = "DELL-015"\nid = "OX8-1"\n')
    assert with_ap.approvals == (("DELL-015", "OX8-1"),)
    assert patchfile.parse(patchfile.to_toml(with_ap)).approvals == with_ap.approvals
    for bad in ('\n[[approval]]\nrow = "DELL-015"\n', '\n[[approval]]\nrow = "a"\nid = "b"\nextra = 1\n'):
        with pytest.raises(FormatError):
            patchfile.parse(text + bad)


def test_the_shipped_fald_patch_is_refused_on_the_real_dell_by_default(dell_stock):
    from mstarfw.image import patchrun

    pf = patchfile.load(REPO / "mstarfw/patches/fald-fade-192-240.toml")
    with pytest.raises(RefusedError, match=r"refused:protected-domain.*DELL-015"):
        patchrun.run(dell_stock, pf, acknowledge_signature=True)


def test_preflight_reports_refused_protected_domain(stock_synth):
    e = _entry(stock_synth, 0x109)
    cand = _flip(stock_synth, e.address + 33)
    c = preflight.protected_check(cand, stock_synth)
    assert c is not None and c.status == preflight.FAIL and c.detail.startswith("refused:protected-domain")
    assert preflight.protected_check(stock_synth, stock_synth) is None
    assert preflight.protected_check(cand, None) is None
    from typer.testing import CliRunner

    from mstarfw.cli import app

    import tempfile

    with tempfile.TemporaryDirectory() as td:
        a, b = Path(td) / "ref.bin", Path(td) / "cand.bin"
        a.write_bytes(stock_synth)
        b.write_bytes(cand)
        res = CliRunner().invoke(app, ["preflight", str(b), "--reference", str(a)])
        assert res.exit_code == 1 and "refused:protected-domain" in res.output and "NO-GO" in res.output
        ok = CliRunner().invoke(app, ["preflight", str(a), "--reference", str(a)])
        assert "refused:protected-domain" not in ok.output
    doc = preflight.usb_preflight(stock_synth, cand, family="dell-up2718q")
    if doc["gates"][0]["status"] == "pass":  # synthetic images may not match the Dell anchors; when they do, the gate must carry the refusal
        assert any(c["check"] == "protected-domain" for g in doc["gates"] for c in g["checks"])


# --------------------------------------------------------------------------------------------- registers


def test_register_refusal_list_is_derived_from_the_data():
    got = {(r.start, r.end) for r in protected.register_refusals() if not r.unresolved}
    assert got == RIU_EXPECTED
    banks = {(r.start, r.end) for r in protected.register_refusals() if r.unresolved}
    assert banks == {(0x170200, 0x170300), (0x173000, 0x173100)}
    for idx in (0x103300, 0x1033FF, 0x103380, 0x100E80, 0x100544, 0x10054C, 0x170200, 0x1702FF, 0x173000):
        assert protected.register_refusal(idx), hex(idx)
    for idx in (0x1032FF, 0x103400, 0x100E81, 0x100545, 0x10054D, 0x170300, 0x2E8048):
        assert protected.register_refusal(idx) is None, hex(idx)


# --------------------------------------------------------------------------------------------- the Dell dangerous ranges, one by one

# (range id, start, end, catalogue row): app offsets, end exclusive
DELL_IMAGE_RANGES = [
    ("fald-config-struct", 0x1BA76C, 0x1BA7B4, "DELL-015"),
    ("led-start-up-frames", 0x1BA7B8, 0x1BAB0C, "DELL-022"),
    ("zone-channel-map", 0x1BAEEE, 0x1BB1EE, "DELL-038"),
    ("led-device-table", 0x1BB1F0, 0x1BB250, "DELL-021"),
    ("led-driver-init-table", 0x1BB250, 0x1BB272, "DELL-022"),
    ("led-level-budget-pwm-words", 0x1BB274, 0x1BB27E, "DELL-008"),
]
DELL_FAMILY_RANGES = [
    ("backlight_set_hdr_mode", 0x27A682, 0x27A854, "DELL-009"),
    ("backlight_thermal_fallback", 0x27A854, 0x27A9EC, "DELL-025"),
]


def _dell_image_bytes(sha: str) -> bytes:
    data = _listed_bytes(sha)
    if data is None or data.startswith(b"version https://git-lfs"):
        pytest.skip(f"{sha[:12]}: image absent or Git LFS pointer")
    return data


@pytest.mark.parametrize("sha", [DELL_UPDATE_SHA256])
def test_dangerous_ranges_are_refused_on_the_dell_update_image(sha):
    """A synthetic one-byte edit at the first and last byte of every range is refused (unapproved, row named); the byte just outside the range is not flagged by that range."""
    data = _dell_image_bytes(sha)
    rows = [(i, s, e, row, s, e) for i, s, e, row in DELL_IMAGE_RANGES]
    rows += [(i, s, e, row, s - protected.APP_BASE, e - protected.APP_BASE) for i, s, e, row in DELL_FAMILY_RANGES]
    for rid, _s, _e, row, a, b in rows:
        for at in (a, b - 1):
            v = protected.check_change(data, None, app_spans=[(at, at + 1)])
            assert not v.ok and any(f.range_id == rid and f.row == row for f in v.unapproved), (sha[:12], rid, hex(at))
            with pytest.raises(RefusedError, match="^refused:protected-domain"):
                protected.enforce(data, None, app_spans=[(at, at + 1)])
        for at in (a - 1, b):
            v = protected.check_change(data, None, app_spans=[(at, at + 1)])
            assert not any(f.range_id == rid for f in v.unapproved), (sha[:12], rid, hex(at))


def test_both_dell_images_carry_the_same_dangerous_image_ranges():
    d = protected.load("dell-up2718q")
    by = {im.sha256 or "dump": {(r.id, r.start, r.end, r.catalogue_row, r.sha256_16) for r in im.ranges if r.domain == "dangerous"} for im in d.images}
    assert by["dump"] == by[DELL_UPDATE_SHA256]
    assert {x[0] for x in by[DELL_UPDATE_SHA256]} == {i for i, *_ in DELL_IMAGE_RANGES}
    got = {(r.id, r.start, r.end, r.catalogue_row) for r in d.family_ranges if r.domain == "dangerous"}
    assert {(i, s, e, row) for i, s, e, row in DELL_FAMILY_RANGES} <= got


def test_the_shipped_fald_patch_stays_refused_on_the_dell_update_image():
    from mstarfw.image import patchrun

    pf = patchfile.load(REPO / "mstarfw/patches/fald-fade-192-240.toml")
    for sha in (DELL_UPDATE_SHA256,):
        with pytest.raises(RefusedError, match=r"refused:protected-domain.*DELL-015"):
            patchrun.run(_dell_image_bytes(sha), pf, acknowledge_signature=True)


def test_data_validates_against_a_json_schema():
    jsonschema = pytest.importorskip("jsonschema")
    raw = _raw("dell-up2718q")
    jsonschema.validate(raw, {"type": "object", "required": ["schema", "family", "images", "family_ranges", "dangerous_family_ranges"],
                              "properties": {"schema": {"const": "mstarfw.protected-domains/2"}}})
    rng = {"type": "object", "required": ["domain", "kind", "space", "start", "end", "reason", "catalogue_row", "classification"],
           "properties": {"domain": {"enum": ["hdcp", "dangerous"]}, "start": {"type": ["string", "null"], "pattern": "^0x[0-9a-f]+$"},
                          "end": {"type": ["string", "null"], "pattern": "^0x[0-9a-f]+$"}, "sha256_16": {"type": ["string", "null"], "pattern": "^[0-9a-f]{16}$"}}}
    for im in raw["images"]:
        for r in im["ranges"] + im.get("dangerous", []):
            jsonschema.validate(r, rng)
    for r in raw["family_ranges"] + raw["dangerous_family_ranges"]:
        jsonschema.validate(r, rng)


# --------------------------------------------------------------------------------------------- classification records

CLASSES_GOLDEN = REPO / "tests/golden/protected_domains/classes.txt"


def _class_lines(family: str) -> list[str]:
    d = protected.load(family)
    out = [f"{family}|*|partition-class|{i:04x}|{c.klass}|{c.state}|{c.release_decision}" for i, c in d.partition_classes]
    for im in d.images:
        out += [f"{family}|{im.name}|{r.id}|{r.start}|{r.end}|{r.classification.klass}|{r.classification.state}|{r.classification.release_decision}" for r in im.ranges]
    out += [f"{family}|*|{r.id}|{r.start}|{r.end}|{r.classification.klass}|{r.classification.state}|{r.classification.release_decision}" for r in d.family_ranges]
    return out


def test_classification_golden_for_every_family_it_lists():
    """Class and state of every record, per family. A family that is not in the golden yet (a new data file) is covered by the lint
    tests below; regenerate with UPDATE_GOLDEN=classes after a deliberate change."""
    import os

    lines = [x for f in FAMILIES for x in _class_lines(f)]
    if os.environ.get("UPDATE_GOLDEN") == "classes":
        CLASSES_GOLDEN.write_text("\n".join(lines) + "\n", encoding="utf-8")
    want = CLASSES_GOLDEN.read_text(encoding="utf-8").splitlines()
    listed = {x.split("|")[0] for x in want}
    assert [x for x in lines if x.split("|")[0] in listed] == want


def test_every_record_of_every_family_has_a_class_and_a_state_and_unknown_is_protected():
    n = 0
    for f in FAMILIES:
        d = protected.load(f)
        for r in [x for im in d.images for x in im.ranges] + list(d.family_ranges):
            c = r.classification
            assert c is not None and c.klass and c.state in ("protected", "provisional", "general"), (f, r.id)
            assert c.klass != "U" or c.state == "protected", (f, r.id)
            if c.state in ("provisional", "general"):
                assert c.evidence and c.release_decision, (f, r.id)
            if r.domain == "hdcp" and (f, r.id) not in RELEASED_HDCP_RANGES:
                assert c.state in ("protected", "provisional"), (f, r.id)
            if r.domain == "hdcp" and c.state == "general":  # only an explicit release, and only a G* read-side class
                assert c.klass.startswith("G") and c.release_decision in RELEASES, (f, r.id)
            n += 1
    assert n > 190


def test_a_release_without_a_decision_is_refused():
    for f in FAMILIES:
        raw = _raw(f)
        rec = next((r for im in raw["images"] for r in im.get("dangerous", []) if r["classification"]["state"] == "general"), None)
        if rec:
            rec["classification"]["release_decision"] = None
            with pytest.raises(FormatError, match="release decision"):
                protected.parse(raw)
            return
    pytest.fail("no general dangerous record found to change")


def test_no_catalogue_is_shipped_and_no_approval_works_without_one(monkeypatch):
    monkeypatch.delenv("MSTARFW_CATALOGUE", raising=False)
    monkeypatch.setattr(protected, "load_catalogue", dict)
    assert protected.approval_problem(protected.Approval("DELL-015", "OX8-TEST-DELL-015"), {}, "dell-up2718q")

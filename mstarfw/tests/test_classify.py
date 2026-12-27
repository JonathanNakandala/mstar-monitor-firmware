"""The protected-domains schema v2, `mstarfw classify`, and the no-read harness.

Synthetic images only; no vendor bytes. Marker bytes (0xA5, 0xE7, ...) sit in every protected or unknown span so a read or a leak is
visible; failure messages carry offsets, ids and counts only.
"""

import builtins
import copy
import io
import json
import random
from contextlib import contextmanager
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mstarfw import classification as cl
from mstarfw import protected, synthetic
from mstarfw.cli import app
from mstarfw.core import containers
from mstarfw.core.errors import FormatError
from mstarfw.image import fixcrc

runner = CliRunner()
DATA = Path(protected.__file__).parent / "data" / "protected_domains"
RELEASED_HDCP_RANGES = {("lg-28mq780", "0827"), ("samsung-odyssey-g5", "0816"), ("samsung-odyssey-g5", "0826"),  # REL-1, -4
                              *((f, i) for f in ("ktc-m27p20p", "cooler-master-gp27u", "dough-spectrum-one") for i in ("0817", "0827"))}  # REL-7
OPEN_IDS = {0x110, 0x111}  # the ids the synthetic image carries that the baseline releases (G5)


def _raw(family: str) -> dict:
    return json.loads((DATA / f"{family}.json").read_text(encoding="utf-8"))


def _image() -> bytes:
    """Synthetic image with protected and unknown payloads: 0109 (Secure R2 marker), 0817 key-like, 010f, c002 unknown."""
    return synthetic.build_image(raw_partitions={0x817: b"\xe7" * 64, 0xC002: b"\xd1" * 32, 0x10F: b"\xf3" * 64})


def _closed_spans(data: bytes) -> list[tuple[int, int, str]]:
    """Ground truth, computed without the classifier: the spans no tool may read (every partition outside OPEN_IDS, the boot area)."""
    from mstarfw.image import layout

    lay = layout.scan(data)
    spans = [(0, lay.prefix, "boot-area")]
    spans += [(e.address, e.address + e.length, f"{e.ident:04x}") for e in lay.entries if e.ident not in OPEN_IDS]
    return spans


# ------------------------------------------------------------------------------------------------ schema v2


def test_every_data_file_is_v2_with_a_classification_on_every_record():
    n = 0
    for f in protected.family_names():
        d = protected.load(f)
        for r in [x for im in d.images for x in im.ranges] + list(d.family_ranges):
            assert r.classification is not None, (f, r.id)
            # a v2 file carries explicit records; a v1 file of another author is migrated on load and is then protected (never released)
            assert d.schema == protected.SCHEMA and not r.classification.migrated or (d.schema == protected.SCHEMA_V1 and r.classification.migrated and r.classification.state == "protected"), (f, r.id)
            assert r.classification.klass in cl.CLASSES and r.classification.state in cl.STATES
            n += 1
    assert n >= 190


def test_unknown_is_protected_and_release_needs_evidence_and_a_decision():
    base = {"class": "G1", "state": "general", "evidence": [{"kind": "structural", "source": "x", "grade": "[C]"}], "release_decision": "REL-1"}
    probs: list[str] = []
    assert cl.parse_classification(base, "t", probs) and not probs
    cases = [
        ({**base, "evidence": []}, "without evidence"),
        ({**base, "release_decision": None}, "without a release decision"),
        ({**base, "release_decision": "whatever"}, "release_decision"),
        ({**base, "state": "provisional"}, "without its stop rule"),
        ({**base, "class": "U"}, "must be state protected"),
        ({**base, "class": "P1"}, "secret material"),
        ({**base, "class": "ZZ"}, "taxonomy"),
        ({**base, "state": "released"}, "protected|provisional|general"),
        ({**base, "evidence": [{"kind": "guess", "source": "x", "grade": "[C]", "date": "d"}]}, "evidence[0]"),
    ]
    for rec, word in cases:
        probs = []
        cl.parse_classification(rec, "t", probs)
        assert any(word in p for p in probs), (word, probs)
    probs = []  # demotion needs nothing: a protected record with no evidence is fine
    assert cl.parse_classification({"class": "G1", "state": "protected"}, "t", probs) and not probs


def test_a_v2_file_with_a_record_lacking_evidence_or_a_decision_fails_to_load():
    doc = _raw("hp-u28")
    r = next(x for x in doc["images"][0]["ranges"] if x["classification"]["state"] == "general") if any(
        x["classification"]["state"] == "general" for x in doc["images"][0]["ranges"]) else next(
        x for x in doc["images"][0].get("dangerous", []) if x["classification"]["state"] == "general")
    for key, word in (("evidence", "without evidence"), ("release_decision", "without a release decision")):
        d = copy.deepcopy(doc)
        rs = d["images"][0]["ranges"] + d["images"][0].get("dangerous", [])
        t = next(x for x in rs if x["id"] == r["id"])
        t["classification"][key] = [] if key == "evidence" else None
        with pytest.raises(FormatError, match=word):
            protected.parse(d)
    d = copy.deepcopy(doc)
    d["images"][0]["ranges"][0].pop("classification")
    with pytest.raises(FormatError, match="without a classification"):
        protected.parse(d)  # v2 requires it


def test_v1_files_still_load_and_every_record_is_migrated_to_protected():
    """Backward compatibility (a v1 file keeps working): strip the v2 additions and the ranges must be identical."""
    for f in protected.family_names():
        doc = copy.deepcopy(_raw(f))
        doc["schema"] = protected.SCHEMA_V1
        doc.pop("partition_classes", None)
        for im in doc["images"]:
            for r in im["ranges"] + im.get("dangerous", []):
                r.pop("classification")
        for r in doc["family_ranges"] + doc["dangerous_family_ranges"]:
            r.pop("classification")
        v1 = protected.parse(doc)
        v2 = protected.load(f)
        assert v1.schema == protected.SCHEMA_V1
        key = lambda r: (r.image, r.domain, r.kind, r.space, r.id, r.start, r.end, r.catalogue_row, r.banks)  # noqa: E731
        got1 = sorted((key(r) for im in v1.images for r in im.ranges), key=str) + sorted((key(r) for r in v1.family_ranges), key=str)
        got2 = sorted((key(r) for im in v2.images for r in im.ranges), key=str) + sorted((key(r) for r in v2.family_ranges), key=str)
        assert got1 == got2, f
        assert all(r.classification.migrated and r.classification.state == "protected" for im in v1.images for r in im.ranges), f
        assert all(r.classification.migrated and r.classification.state == "protected" for r in v1.family_ranges), f


def test_010f_is_released_input_chip_firmware_on_ktc_gp27u_and_dough_only():
    """REL-9 (was provisional under REL-2): readable, but modification stays refused."""
    for f in ("ktc-m27p20p", "cooler-master-gp27u", "dough-spectrum-one"):
        d = protected.load(f)
        pc = d.partition_class(0x10F)
        assert pc and (pc.klass, pc.state, pc.release_decision) == ("G6", "general", "REL-9")
        assert {e.kind for e in pc.evidence} >= {"consumer", "release"}
        recs = [r for im in d.images for r in im.ranges if r.id == "010f"]
        assert recs and all(r.role == "peripheral-firmware" and r.classification.klass == "G6" and r.classification.state == "general" for r in recs), f
        assert all(r.raw["closed_runs"] for r in recs), f
        assert all(r.domain == "hdcp" for r in recs)  # modification stays refused: the release is read-side only
        assert pc.ops()["M"] == "N" and pc.readable()
    for f in protected.family_names():  # nothing else moved: Secure R2 slots, key partitions and the registers stay protected secret classes
        d = protected.load(f)
        for r in [x for im in d.images for x in im.ranges] + list(d.family_ranges):
            if (f, r.id) in RELEASED_HDCP_RANGES:  # released read-side only; the hdcp domain is untouched (tests below)
                assert r.domain == "hdcp" and r.classification.klass == "G5" and r.classification.state == "general", (f, r.id)
            elif r.role in ("secure-r2-firmware", "key-container", "pm-key-range") or r.kind == "register":
                assert r.classification.state == "protected" and r.classification.klass in ("P1", "P2", "P3", "U"), (f, r.id)


def test_the_010f_records_no_longer_call_it_secure_r2():
    for f in ("ktc-m27p20p", "cooler-master-gp27u", "dough-spectrum-one"):
        for im in protected.load(f).images:
            for r in im.ranges:
                if r.id == "010f":
                    assert "input front-end chip firmware" in r.reason and "Secure R2" not in r.reason and "sealed" not in r.reason, f


def _flip_at(data: bytes, at: int, _unused: int = 0) -> bytes:
    b = bytearray(data)
    b[at] ^= 0xFF
    return bytes(b)


def test_the_id_rule_message_for_a_classified_partition_is_not_the_secure_r2_text(monkeypatch):
    data = _image()
    sha = __import__("hashlib").sha256(data).hexdigest()
    fam = protected.load("ktc-m27p20p")
    im = protected.ImageEntry("x", sha, fam.images[0].prefix, fam.images[0].table, ())
    fake = protected.FamilyData(fam.family, fam.partition_ids, fam.rule_reason, (im,), (), fam.unresolved, fam.raw, fam.schema, fam.partition_classes)
    monkeypatch.setattr(protected, "load_all", lambda: (fake,))
    monkeypatch.setattr(protected, "load", lambda f: fake)
    from mstarfw.image import layout

    e = next(x for x in layout.scan(data).entries if x.ident == 0x10F)
    v = protected.check_change(data, _flip_at(data, e.address + 3, 0))
    msg = " ".join(f.reason for f in v.refused if f.range_id == "010f")
    assert "classified G6 general" in msg and "REL-9" in msg and "Secure R2" not in msg


# ------------------------------------------------------------------------------------------------ classify


def test_classify_a_synthetic_image_marks_unknown_as_protected(tmp_path):
    p = tmp_path / "s.bin"
    p.write_bytes(_image())
    tr = cl.read_table(p)
    fam, regions = cl.classify_image(tr, p.name)
    assert fam is None
    by = {r.id: r for r in regions}
    assert by["0109"].cls.klass == "P2" and by["0109"].cls.state == "protected" and by["0109"].basis == "id-rule"
    assert by["0817"].cls.klass == "P1" and (by["010f"].cls.klass, by["010f"].cls.state) == ("G6", "protected")  # not in the data: only "probably", still closed
    assert by["c002"].cls.klass == "U" and by["c002"].cls.state == "protected" and by["c002"].basis == "default"
    assert by["0110"].cls.klass == "G5" and by["0110"].cls.state == "general" and by["0110"].cls.readable()
    assert by["boot-area"].cls.state == "protected" and not by["boot-area"].cls.readable()
    assert all(not r.cls.readable() for r in regions if r.klass in ("U", "P1", "P2", "P3"))
    assert all(r.klass != "U" or r.cls.state == "protected" for r in regions)
    # the regions tile the file from the end of the AEON head: no byte is left without a class
    spans = sorted((r.start, r.end) for r in regions if r.nested_in is None)
    assert spans[0][0] == 0 and spans[-1][1] == tr.size and all(a[1] == b[0] for a, b in zip(spans, spans[1:]))


def test_classify_command_text_json_region_unknown_and_family(tmp_path):
    p = tmp_path / "s.bin"
    p.write_bytes(_image())
    r = runner.invoke(app, ["classify", str(p), "--json"])
    assert r.exit_code == 1, r.stdout  # unknown regions are a warning (informative)
    doc = json.loads(r.stdout)
    assert doc["command"] == "classify" and doc["data"]["images"][0]["counts"]["unknown"] >= 1
    assert b"SECURE-R2-MARK".decode() not in r.stdout
    r = runner.invoke(app, ["classify", str(p), "--region", "0109", "--json"])
    assert [x["id"] for x in json.loads(r.stdout)["data"]["images"][0]["regions"]] == ["0109"]
    r = runner.invoke(app, ["classify", str(p), "--unknown", "--json"])
    assert {x["class"] for x in json.loads(r.stdout)["data"]["images"][0]["regions"]} == {"U"}
    r = runner.invoke(app, ["classify", "ktc-m27p20p", "--region", "010f", "--json"])
    rec = json.loads(r.stdout)["data"]["families"][0]
    assert r.exit_code == 0 and rec["records"][0]["state"] == "general" and rec["partition_classes"][0]["id"] == "010f"
    assert runner.invoke(app, ["classify", "no-such-family"]).exit_code != 0
    assert runner.invoke(app, ["classify", str(tmp_path)]).exit_code != 0  # a folder needs --census


def test_census_reads_tables_only(tmp_path):
    for i, parts in enumerate(({0x110: synthetic.make_font(0)}, {0x110: synthetic.make_font(1), 0x120: synthetic.make_font(2)})):
        (tmp_path / f"i{i}.bin").write_bytes(synthetic.build_image(parts))
    (tmp_path / "other.bin").write_bytes(b"not an image" * 10)
    r = runner.invoke(app, ["classify", "--census", str(tmp_path), "--json"])
    cen = json.loads(r.stdout)["data"]["census"]
    assert cen["images"] == 2 and cen["files"] == 3
    assert cen["ids"]["0110"]["images"] == 2 and cen["ids"]["0109"]["flags"] == [0] and cen["ids"]["0110"]["flags"] == [4]


def test_classify_matches_a_listed_image_by_name_and_applies_its_records(tmp_path):
    """A file named like a listed image gets that image's records (here a copy of a synthetic image under the KTC name)."""
    ktc = protected.load("ktc-m27p20p")
    name = ktc.images[0].name
    p = tmp_path / name
    p.write_bytes(_image())
    fam, regions = cl.classify_image(cl.read_table(p), name)
    assert fam == "ktc-m27p20p"
    r10f = next(r for r in regions if r.id == "010f")
    assert r10f.basis == "record" and r10f.cls.klass == "G6" and r10f.cls.state == "general"
    assert next(r for r in regions if r.id == "pm-bank0-key-range").nested_in == "boot-area"


# ------------------------------------------------------------------------------------------------ no-read harness


class _Spy:
    """Records every read made through `open`/`io.open`/`Path.read_bytes` on one file as (offset, length)."""

    def __init__(self, target: Path):
        self.target = str(target)
        self.reads: list[tuple[int, int]] = []

    @contextmanager
    def active(self):
        real = builtins.open
        spy = self

        class Proxy:
            def __init__(self, fh):
                self._fh = fh

            def read(self, n=-1):
                pos = self._fh.tell()
                out = self._fh.read(n)
                spy.reads.append((pos, len(out)))
                return out

            def readinto(self, b):
                pos = self._fh.tell()
                n = self._fh.readinto(b)
                spy.reads.append((pos, n or 0))
                return n

            def __getattr__(self, k):
                return getattr(self._fh, k)

            def __enter__(self):
                self._fh.__enter__()
                return self

            def __exit__(self, *a):
                return self._fh.__exit__(*a)

            def __iter__(self):
                return iter(self._fh)

        def opener(file, mode="r", *a, **k):
            fh = real(file, mode, *a, **k)
            return Proxy(fh) if str(file) == spy.target and "r" in mode and "b" in mode else fh

        old_b, old_io = builtins.open, io.open
        builtins.open = io.open = opener  # type: ignore[assignment]
        try:
            yield self
        finally:
            builtins.open, io.open = old_b, old_io


def _overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def test_classify_never_reads_a_protected_or_unknown_range(tmp_path):
    data = _image()
    p = tmp_path / "s.bin"
    p.write_bytes(data)
    closed = _closed_spans(data)
    spy = _Spy(p)
    with spy.active():
        tr = cl.read_table(p)
        cl.classify_image(tr, p.name)
        r = runner.invoke(app, ["classify", str(p), "--json"])
    assert r.exit_code == 1 and spy.reads
    probes = {(at, len(containers.TABLE_MAGIC)) for at in cl.table_candidates()}
    for rd in spy.reads:
        rng = (rd[0], rd[0] + rd[1])
        hit = [n for a, b, n in closed if _overlap(rng, (a, b))]
        # the only reads inside a closed span are the declared 8-byte magic probes (an equality verdict; the bytes are never returned)
        assert not hit or rd in probes, f"read of {rd[1]} bytes at {rd[0]:#x} touches {hit}"
    # and almost nothing is read at all: the table (a few hundred bytes) and the probes
    assert sum(n for _, n in spy.reads) < 2 * (14 + 11 * len(tr.entries)) + 8 * len(cl.table_candidates()) * 2 + 64


def test_table_probes_stay_out_of_every_listed_protected_span():
    """The declared probe offsets (8 bytes each) never fall into a record of the protected-domains data of any family."""
    probes = [(at, at + 8) for at in cl.table_candidates()]
    bad = []
    for d in protected.load_all():
        for im in d.images:
            for r in im.ranges:
                if r.space == "flash" and r.kind == "partition" or r.id.startswith("pm-"):
                    lo, hi = r.span(1 << 24)
                    bad += [(d.family, r.id, f"{a:#x}") for a, b in probes if a < hi and lo < b]
    assert bad == []


def _run_tool(tool: str, path: Path, work: Path) -> str:
    """The text a tool produces (stdout plus every file it writes into `work`), for the dependency comparison."""
    if tool == "classify":
        r = runner.invoke(app, ["classify", str(path), "--json"])
    elif tool == "identify":
        r = runner.invoke(app, ["identify", str(path)])
    elif tool == "strings":
        r = runner.invoke(app, ["strings", "list", str(path)])
    elif tool == "pm-extract":
        out = work / "pm"
        r = runner.invoke(app, ["pm", "extract", str(path), str(out)])
        return r.stdout + "".join(f"{f.name}:{f.read_bytes().hex()}" for f in sorted(out.glob("*")))
    elif tool == "pm-mirror":
        r = runner.invoke(app, ["pm", "mirror", str(path), "--json", "--offsets"])
    elif tool == "library-scan":
        repo = work / "repo"
        (repo / "firmware-library").mkdir(parents=True, exist_ok=True)
        (repo / "fw").mkdir(exist_ok=True)
        (repo / "fw" / "a.bin").write_bytes(path.read_bytes())
        import mstarfw.image.library as lib

        (repo / "firmware-library" / "sources.json").write_text(json.dumps({"schema": lib.SOURCES_SCHEMA, "roots": ["fw"], "excluded": [], "rules": [
            {"glob": "fw/*", "vendor": "Acme", "model": "TESTMON", "obtained": "vendor-package", "source": "unit test"}]}))
        r = runner.invoke(app, ["library", "scan", "--repo", str(repo), "--json", "--write"])
        return r.stdout + (repo / "firmware-library" / "catalog.json").read_text()
    else:
        raise AssertionError(tool)
    return r.stdout


def _mutate(data: bytes, a: int, b: int) -> bytes:
    buf = bytearray(data)
    for i in range(a, b, 61):
        buf[i] ^= 0x5A
    return bytes(buf)


def _pm_image() -> tuple[bytes, tuple[int, int]]:
    """Two PM banks of code-like bytes with a FAKE key-like blob in bank 0 (same construction as test_pm_discover)."""
    buf = bytearray(_image())
    blob_at = 0x4A13
    for n, base in enumerate((0x10080, 0x20080)):
        rnd = random.Random(300 + n)
        alphabet = [rnd.randrange(256) for _ in range(24)]
        code = bytearray(rnd.choice(alphabet) for _ in range(0x6000))
        code[0:3] = b"\x02\x29\xb8"
        if n == 0:
            rb = random.Random(1)
            code[blob_at:blob_at + 250] = bytes(rb.sample(range(256), 200) + [rb.randrange(256) for _ in range(50)])
        buf[base:base + 0xFF80] = bytes(code) + b"\xff" * (0xFF80 - len(code))
    return fixcrc.fix(bytes(buf)).data, (0x10080 + blob_at, 0x10080 + blob_at + 250)


# Tools whose output still depends on a protected or unknown span, found by the first run of this harness. The set may only
# SHRINK: a new dependency fails the test, a dependency that went away must be deleted here. Each entry names the span class.
# classify and the masked pm-extract path are the ones that must stay empty of protected-span dependence (see the two tests below).
KNOWN_READERS: dict[str, set[str]] = {
    "identify": {"0109", "0817", "010f", "c002", "0810", "0820", "d000"},  # whole-file sha256 over every byte
    "strings": {"0810", "0820"},  # the string and bitmap partitions are decoded; the baseline does not release 0810/0820
    "library-scan": {"0109", "0817", "010f", "c002", "0810", "0820", "d000"},  # whole-file identity hashes; no hash of key partitions or PM key regions is taken
    # no statistic over the key window is output any more (distinct ratio, entropy, ones fraction, KSV header positions, whole-bank and whole-file
    # hashes of key-bearing windows are gone); the sealed detector still decides the verdict and the offsets of the masked span from its bytes, so a
    # mutation still moves those offsets. test_pm_bank.py proves the outputs carry no key piece and no statistic field.
    "pm-extract": {"pm-key-window"},  # verdict and offsets only
    "pm-mirror": {"pm-key-window"},  # sealed in-memory bank comparison: counts, verdict, offsets
}


def _dependencies(tool: str, tmp_path: Path) -> set[str]:
    base_img, key = _pm_image() if tool.startswith("pm-") else (_image(), None)
    p = tmp_path / "x.bin"
    p.write_bytes(base_img)
    w0 = tmp_path / "w0"
    w0.mkdir()
    ref = _run_tool(tool, p, w0)
    spans = [(a, b, n) for a, b, n in _closed_spans(base_img) if n != "boot-area"]
    if key:
        spans = [(key[0], key[1], "pm-key-window")]
    hit = set()
    for i, (a, b, name) in enumerate(spans):
        q = tmp_path / f"m{i}.bin"
        q.write_bytes(_mutate(base_img, a, b))
        w = tmp_path / f"w{i + 1}"
        w.mkdir()
        if _run_tool(tool, q, w).replace(q.name, p.name).replace(str(w), str(w0)) != ref.replace(str(w0), str(w0)):
            hit.add(name)
    return hit


@pytest.mark.parametrize("tool", ["classify", "identify", "strings", "library-scan", "pm-extract", "pm-mirror"])
def test_tool_output_depends_on_no_protected_or_unknown_span_beyond_the_ratchet(tool, tmp_path):
    got = _dependencies(tool, tmp_path)
    allowed = KNOWN_READERS.get(tool, set())
    assert got <= allowed, f"{tool} now depends on protected/unknown span(s) {sorted(got - allowed)}"
    assert allowed <= got, f"{tool} no longer depends on {sorted(allowed - got)}: remove them from KNOWN_READERS"


def test_classify_output_is_independent_of_every_protected_span(tmp_path):
    assert _dependencies("classify", tmp_path) == set()

"""What the reading commands open on listed files, and that nothing else opens: 0817/0827, the start-up area, a partition whose
length is in its own header, and the registers closed as a precaution. Made-up images only."""

import hashlib
import json
import random
import struct
from functools import cache
from dataclasses import replace

import aeonasm
import pytest
from test_classify_osd_release import key_like
from typer.testing import CliRunner

from mstarfw import protected, protected_layout, synthetic
from mstarfw.cli import app
from mstarfw.codecs import deflate
from mstarfw.codecs.resources import StringContainer
from mstarfw.core import containers
from mstarfw.core.errors import RefusedError
from mstarfw.image import access, bootareas, codescan, edit, edidscan, layout, leftout, opened, osd_fingerprint, rawstrings, search, toolchain
from mstarfw.image.model import FirmwareImage

runner = CliRunner()
built = pytest.mark.skipif(not hasattr(codescan._native, "code_scan"), reason="mstar_native with code_scan is not built (see mstar-py/README.md)")
counts = pytest.mark.skipif("calls_closed" not in (codescan._native.code_scan(bytes(64), 0x203800, []) if hasattr(codescan._native, "code_scan") else {}),
                            reason="mstar_native is older than `calls_closed`")
KEY0, KEY1 = (0x10200, 0x10400), (0x20200, 0x20400)
MARKS = {0x300: b"IN-THE-BOOT-CODE", 0x10180: b"IN-BANK-ZERO", 0x10280: b"IN-KEY-AREA-ZERO", 0x20180: b"IN-BANK-ONE", 0x20280: b"IN-KEY-AREA-ONE"}


def run(*args, code=0):
    r = runner.invoke(app, [str(a) for a in args])
    assert r.exit_code == code, r.output
    return r.stdout


def report(*args, code=0):
    return json.loads(run(*args, "--json", code=code))


def key(span, tag="[C]", name="key"):
    return protected.Range("t", "t", "hdcp", "image", "flash", name, *span, "test", tag=tag, role="pm-key-range")


def released(data):
    """The records that release 0817 and 0827, moved to where they lie in `data`."""
    real = {r.id: r for im in protected.load("ktc-m27p20p").images for r in im.ranges if r.id in ("0817", "0827")}
    place = {f"{e.ident:04x}": e for e in layout.scan(data).entries}
    return [replace(r, start=place[i].address, end=place[i].address + place[i].length) for i, r in real.items() if i in place]


def list_it(monkeypatch, data, ranges):
    """Make `data` a listed file with these records: by its hash alone."""
    sha, before = hashlib.sha256(data).hexdigest(), protected.find_image
    entry = protected.ImageEntry("made-up.bin", sha, 0x30080, 0x32080, tuple(ranges))
    monkeypatch.setattr(protected, "find_image", lambda s: (replace(protected.load("ktc-m27p20p"), family_ranges=()), entry) if s == sha else before(s))
    return data


def save(tmp_path, data, name="image.bin"):
    path = tmp_path / name
    path.write_bytes(data)
    return path


def stored(content):
    return len(containers.build_partition_blob(deflate.compress(content, deflate.ZlibParams(9, 8)), len(content)))


def fitting(made, ident):
    """The first of these containers whose stored size is that of the release."""
    return next(c for c in made if stored(c) == osd_fingerprint.FINGERPRINT[ident]["length"])


@cache
def released_0817():
    return fitting((synthetic.make_bitmaps(sizes=[(4, 4, 1)] * 19 + [(w, 8, 1)], seed=seed) for seed in range(40) for w in range(285, 305)), 0x817)


@cache
def released_0827():
    def texts(seed, extra):
        rnd = random.Random(seed)
        langs = [[("".join(chr(rnd.randrange(0x41, 0x5A)) for _ in range(5 + (i < extra))) + "\0").encode("utf-16le") for i in range(102)] for _ in range(2)]
        return StringContainer(b"MST\0" + bytes(60), bytes(12), 0, langs).serialise()

    return fitting((texts(seed, extra) for seed in range(20) for extra in range(0, 102, 3)), 0x827)


# -- 0817 and 0827 --------------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def menu_image():
    return synthetic.build_image({0x810: synthetic.make_bitmaps(), 0x817: released_0817(), 0x827: released_0827()})


@pytest.fixture()
def menus(tmp_path, monkeypatch, menu_image):
    """(a listed file whose 0817 and 0827 are released, the same file with one byte changed)."""
    list_it(monkeypatch, menu_image, released(menu_image))
    changed = bytearray(menu_image)
    changed[-1] ^= 1
    return save(tmp_path, menu_image), save(tmp_path, bytes(changed), "changed.bin")


def test_where_reads_the_menu_partitions_of_the_listed_file_only(menus):
    path, changed = menus
    names = [{r.name for r in search.regions(FirmwareImage.view(p))} for p in menus]
    assert {"part 0817", "part 0827"} <= names[0] and not {"part 0817", "part 0827"} & names[1]
    want = "hex:" + released_0827()[-24:].hex()
    assert "part 0827" in {h["region"] for h in report("where", want, path)["data"]["images"][0]["hits"]}
    doc = report("where", want, changed, code=1)
    assert any("0827" in r["what"] for r in doc["data"]["images"][0]["left_out"])


READERS = [("strings", "list"), ("strings", "check"), ("resources",), ("list",), ("map",), ("components",), ("toolchain",), ("triage",), ("edid",), ("font", "map"),
           ("compare", "partitions"), ("compare", "summary")]


@pytest.mark.parametrize("command", READERS, ids=" ".join)
def test_no_reading_command_calls_them_closed_on_the_listed_file(menus, command):
    path, changed = menus
    twice = [path] if command[0] == "compare" else []
    text = run(*command, path, *twice)
    assert "HDCP key" not in text
    left = json.dumps(report(*command, path, *twice)["data"].get("left_out", []))
    if command != ("font", "map"):  # fonts and texts of the menu that is shown: 0827 is not that menu
        assert "0817" not in left and "0827" not in left
    if command[0] == "strings":
        return  # a changed file has no text container that may be read: `test_the_text_command_...`
    twice = [changed] if command[0] == "compare" else []
    data = report(*command, changed, *twice)["data"]
    assert "0817" in json.dumps(data.get("left_out") or data.get("scan") or data)
    assert "left out" in run(*command, changed, *twice) or command[0] == "edid"


def test_the_text_command_reads_0827_and_the_writing_one_does_not(menus, tmp_path):
    path, changed = menus
    assert len(report("strings", "list", path)["data"]["items"]) == 102
    assert "no string container" in run("strings", "list", changed, "--json", code=3)
    out = tmp_path / "new.bin"
    assert "no string container" in runner.invoke(app, ["strings", "set", str(path), "1", "--set", "lang0=x", "--out", str(out)]).output
    assert not out.exists()


def test_extract_writes_them_for_the_listed_file_only(menus, tmp_path):
    path, changed = menus
    run("extract", path, "--out", tmp_path / "a")
    doc = report("extract", changed, "--out", tmp_path / "b")
    assert (tmp_path / "a/parts/0817.bin").read_bytes() == released_0817() and (tmp_path / "a/parts/0827.bin").read_bytes() == released_0827()
    assert {p.name for p in (tmp_path / "b/parts").iterdir()} == {"0810.bin"}
    manifest = json.loads((tmp_path / "a/manifest.json").read_text())
    assert "read_only" in next(p for p in manifest["parts"] if p["id"] == "0817")
    assert {"0817", "0827"} <= {r["what"][10:14] for r in doc["data"]["left_out"]}


def test_a_listed_file_with_other_contents_in_them_keeps_them_closed(monkeypatch):
    right_size = {i: key_like(osd_fingerprint.FINGERPRINT[i]["length"]) for i in (0x817, 0x827)}
    for parts in (right_size, {0x817: synthetic.make_bitmaps(), 0x827: synthetic.make_strings()}):  # wrong contents; wrong size
        data = synthetic.build_image(parts)
        with monkeypatch.context() as patch:
            list_it(patch, data, released(data))
            img = FirmwareImage.view_of(data)
            assert img.part(0x817).opaque and img.part(0x827).opaque and img.part(0x817).content is None


def test_a_record_that_is_not_a_release_opens_nothing(monkeypatch, menu_image):
    digest = hashlib.sha256(menu_image).hexdigest()
    for other in ({"state": "candidate"}, {"klass": "G4"}, None):
        keep = [replace(r, classification=other and replace(r.classification, **other)) for r in released(menu_image)]
        with monkeypatch.context() as patch:
            list_it(patch, menu_image, keep)
            assert opened.menu_ids(digest) == frozenset() and FirmwareImage.view_of(menu_image).part(0x827).opaque


def test_no_command_that_changes_or_builds_gets_them(menus, tmp_path):
    """The opening is for reading: patch, replace, build and flash checks see the old rule on the very same file."""
    path, _ = menus
    data = path.read_bytes()
    assert {0x0107, 0x0109, 0x0817, 0x0827, 0xD000} == set(containers.OPAQUE_IDS) and {0x0817, 0x0827} <= protected.hdcp_partition_ids()
    for ident in (0x0817, 0x0827):
        for img in (FirmwareImage.view_of(data), FirmwareImage.read(path), FirmwareImage.parse(data)):
            with pytest.raises(RefusedError, match="never replaced"):
                edit.replace_partition(img, ident, b"x" * 8, allow_resize=True)
        assert FirmwareImage.read(path).part(ident).opaque and access.close_parsed(containers.parse_image(data), data).partitions[ident].opaque_reason
        at = FirmwareImage.parse(data).part(ident).address
        changed = bytearray(data)
        changed[at + 40] ^= 1
        verdict = protected.check_change(data, bytes(changed))
        assert not verdict.ok
        new = save(tmp_path, b"x" * 8, f"{ident:x}.bin")
        assert "never replaced" in runner.invoke(app, ["replace", str(path), "--part", f"{ident:04x}", "--content", str(new), "--out", str(tmp_path / "out.bin")]).output
        doc = json.loads(runner.invoke(app, ["preflight", str(save(tmp_path, bytes(changed), "c.bin")), "--reference", str(path), "--json"]).stdout)
        assert "opaque-partitions" in json.dumps(doc) and doc["exit_code"] != 0
    assert not (tmp_path / "out.bin").exists()


def test_the_view_gives_back_the_same_file(menus):
    for path in menus:
        assert FirmwareImage.view(path).to_bytes() == path.read_bytes()


# -- the start-up area ----------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def boot_image():
    data = bytearray(synthetic.build_image())
    for at, mark in MARKS.items():
        data[at : at + len(mark) + 1] = mark + b"\0"
    return bytes(data)


def seen(data, tmp_path):
    """Which marks each reading way finds."""
    img, path = FirmwareImage.view_of(data), save(tmp_path, data, "boot.bin")
    regions = {"where": [r.data for r in search.regions(img)], "edid": [r.data for r in edidscan.plan(data).regions], "edid --raw": [r.data for r in edidscan.raw_plan(data).regions],
               "rawstrings": [b for _, b in rawstrings.read_spans(path, rawstrings.build_plan(path, sha256=hashlib.sha256(data).hexdigest()).allowed)]}
    return {way: {m.decode() for m in MARKS.values() if any(m in b for b in blobs)} for way, blobs in regions.items()}


def test_the_start_up_area_opens_around_recorded_key_areas(monkeypatch, boot_image, tmp_path):
    list_it(monkeypatch, boot_image, [key(KEY0), key(KEY1, "[I]")])
    for way, marks in seen(boot_image, tmp_path).items():
        assert marks == {"IN-THE-BOOT-CODE", "IN-BANK-ZERO", "IN-BANK-ONE"}, way
    areas = [a for a in leftout.of_file(FirmwareImage.view_of(boot_image)) if a.end < 0x30080]
    assert [(a.start, a.end, a.grade) for a in areas] == [(*KEY0, leftout.COPY), (*KEY1, leftout.CAUTION)]


def test_a_bank_without_a_record_stays_closed_as_a_whole(monkeypatch, boot_image, tmp_path):
    """KTC M27P20P and Cooler Master GP27U: bank 1."""
    list_it(monkeypatch, boot_image, [key(KEY0, "[I]")])
    for way, marks in seen(boot_image, tmp_path).items():
        assert marks == {"IN-THE-BOOT-CODE", "IN-BANK-ZERO"}, way
    (bank,) = [a for a in leftout.of_file(FirmwareImage.view_of(boot_image)) if a.start == 0x20080]
    assert (bank.end, bank.grade) == (0x30080, leftout.CAUTION) and "bank 1" in bank.what
    assert (0x20080, 0x30080) in [s[:2] for s in access.image_access(boot_image).spans]  # components and triage
    assert not any(b"IN-BANK-ONE" in blob for _, blob in toolchain.regions(boot_image)[0])


@pytest.mark.parametrize("records", [[], [key((0x10100, 0x196C0), "[U]")], [key((0x10000, 0x10400))]], ids=["none", "place unknown", "outside the banks"])
def test_no_usable_record_means_the_whole_area_stays_closed(monkeypatch, boot_image, tmp_path, records):
    list_it(monkeypatch, boot_image, records)
    assert all(not marks for marks in seen(boot_image, tmp_path).values())
    first = leftout.boot(boot_image, 0x30080)
    assert [(a.start, a.end) for a in first] == [(0, 0x33880)]


def test_a_changed_or_unlisted_file_keeps_it_closed(monkeypatch, boot_image, tmp_path):
    changed = bytearray(boot_image)
    changed[-1] ^= 1
    list_it(monkeypatch, boot_image, [key(KEY0), key(KEY1)])
    assert all(not marks for marks in seen(bytes(changed), tmp_path).values())


def test_the_layout_of_a_listed_file_opens_it_too(monkeypatch, boot_image, tmp_path):
    """As for a full dump: its hash is its own, its partition table is the listed one."""
    parts = tuple(protected.Range("t", "t", "hdcp", "partition", "flash", f"{e.ident:04x}", e.address, e.address + e.length, "test")
                  for e in layout.scan(boot_image).entries if e.ident == 0x109)
    entry = protected.ImageEntry("t", None, 0x30080, 0x32080, (*parts, key(KEY0), key(KEY1)))
    monkeypatch.setattr(protected_layout, "layout_docs", lambda: (replace(protected.load("ktc-m27p20p"), images=(entry,), family_ranges=()),))
    assert all(marks == {"IN-THE-BOOT-CODE", "IN-BANK-ZERO", "IN-BANK-ONE"} for marks in seen(boot_image, tmp_path).values())
    other = synthetic.build_image(gap=8)  # the partitions lie elsewhere
    assert leftout.boot(other, 0x30080)[0].end == 0x33880


def test_toolchain_skips_the_recorded_key_areas(monkeypatch, boot_image):
    assert any(b"IN-KEY-AREA-ZERO" in b for _, b in toolchain.regions(boot_image)[0])  # unlisted: nothing says where the area is
    list_it(monkeypatch, boot_image, [key((0x10100, 0x10300), "[U]")])
    blobs, _, areas = toolchain.regions(boot_image)
    assert not any(b"IN-KEY-AREA-ZERO" in b for _, b in blobs) and any(b"IN-BANK-ONE" in b for _, b in blobs)
    assert any((a.start, a.end) == (0x10100, 0x10300) and "somewhere in here" in a.what for a in areas)


def test_the_banks_of_the_real_records():
    """KTC and GP27U keep bank 1 closed; the others with a record have one for both banks; the rest stay closed whole."""
    got = {}
    for doc in protected.load_all():
        for im in doc.images:
            held = bootareas.closed(im.prefix, list(im.ranges)) if im.prefix else []
            got.setdefault(doc.family, set()).add("whole" if held and held[0].start == 0 else tuple(c.start for c in held if c.what.startswith("standby program bank")))
    assert got["ktc-m27p20p"] == got["cooler-master-gp27u"] == {(0x20080,)}
    assert got["dell-up2718q"] == got["dell-up3218k"] == got["lg-28mq780"] == {()} and got["hp-u28"] == {(0x30080,)}
    assert got["dough-spectrum-one"] == got["samsung-odyssey-g5"] == got["dell-s718ql"] == got["lg-27gl850"] == {"whole"}


# -- a partition whose length is in its own header --------------------------------------------------------------------------------


def with_loose(content=b"LOOSE-PARTITION " * 40, ident=0x881, *, flag=4, spoil=0):
    data = bytearray(synthetic.build_image())
    table = layout.scan(bytes(data)).table_at
    n = struct.unpack_from(">H", data, table + 12)[0]
    blob = bytearray(containers.build_partition_blob(deflate.compress(content, deflate.ZlibParams(9, 8)), len(content)) if flag & 4 else content)
    if spoil:
        blob[-spoil] ^= 1
    struct.pack_into(">H", data, table + 12, n + 1)
    struct.pack_into(">HIIB", data, table + 14 + 11 * n, ident, len(data), 0xCCCCCCCC, 0xCC)
    return bytes(data + struct.pack(">I", len(blob)) + bytes([flag]) + bytes(7) + bytes.fromhex("12345678") + blob)


def test_every_reader_gets_a_partition_whose_length_is_in_its_header(tmp_path):
    path = save(tmp_path, with_loose(synthetic.make_strings(languages=2, count=9)))
    assert "part 0881" in {r.name for r in search.regions(FirmwareImage.view(path))}
    text = {c: run(*c.split(), path) for c in ("list", "resources", "map")}
    assert all("0881" in t and "its end agree" in t for t in text.values())
    assert any(i["id"].startswith("0881") for i in report("strings", "list", path)["data"]["items"]) or "0881" in run("strings", "check", path)
    run("extract", path, "--out", tmp_path / "x")
    assert (tmp_path / "x/parts/0881.bin").read_bytes() == synthetic.make_strings(languages=2, count=9)
    doc = report("where", "zz-not-there", path, code=1)
    assert not any("0881" in x for x in doc["data"]["images"][0]["not_covered"]) and any("0881 was searched" in n for n in doc["notes"])


def test_where_finds_it_and_says_when_the_length_is_not_certain(tmp_path):
    good, bad = (save(tmp_path, with_loose(spoil=s), f"{s}.bin") for s in (0, 1))
    for path, words in ((good, "at its end agree"), (bad, "not certain")):
        doc = report("where", "LOOSE-PARTITION", path)
        assert {h["region"] for h in doc["data"]["images"][0]["hits"]} == {"part 0881"} and any(words in n for n in doc["notes"])
    assert "not certain" in run("list", bad)


def test_a_loose_partition_with_a_closed_number_or_a_false_length_stays_closed():
    for ident in (0x109, 0x10A, 0x817, 0x827):
        data = with_loose(ident=ident)
        assert not FirmwareImage.view_of(data).loose and not access.view_parsed(containers.parse_image(data), data).loose
    data = bytearray(with_loose(flag=0))
    at = data.rfind(bytes.fromhex("12345678")) - 12
    first = layout.scan(bytes(data)).entries[0]
    struct.pack_into(">I", data, at, 0x7FFFFFFF)  # runs out of the file
    assert not FirmwareImage.view_of(bytes(data)).loose
    table = [containers.Entry(first.ident, at + 4, 100, 0)]  # or into another partition
    q = {"kind": "header-length", "id": "0881", "fits": True, "table_address": at, "stream_at": at + 16, "end": at + 40, "header_flag": 0, "stream_length": 24}
    assert not opened.loose(bytes(data), (q,), table, 0, frozenset()) and opened.loose(bytes(data), (q,), [], 0, frozenset())


def test_nothing_changes_a_loose_partition():
    data = with_loose()
    img = FirmwareImage.view_of(data)
    assert img.to_bytes() == FirmwareImage.parse(data).to_bytes() and not FirmwareImage.parse(data).loose
    with pytest.raises(Exception, match="no partition 0881"):
        edit.replace_partition(img, 0x881, b"x")


# -- registers and calls in `code` ------------------------------------------------------------------------------------------------


@pytest.fixture()
def demo(tmp_path, monkeypatch):
    data, at = aeonasm.demo_image()
    ranges = [protected.Range("t", "t", "hdcp", "image", "ap-code", "code", at["print"], at["choose"], "test", tag="[C]")]
    monkeypatch.setattr(protected_layout, "match", lambda data: ("t", ranges, []))
    return save(tmp_path, data), at


@built
@pytest.mark.parametrize("grade", [leftout.CAUTION, leftout.COPY])
def test_a_precaution_register_is_listed_with_its_mark(demo, monkeypatch, grade):
    path, _ = demo
    monkeypatch.setattr(leftout, "_registers", lambda: ((0x450010, 0x450011, "test registers", grade),))
    if grade == leftout.COPY:
        assert "left out by mstarfw" in run("code", "refs", path, "0x450010", "--json", code=3)
        assert {"uses": 1, "grade": grade, "what": "test registers"} in report("code", "summary", path)["data"]["left_out_uses"]
        return
    doc = report("code", "refs", path, "0x450010")
    (use,) = doc["data"]["found"][0]["uses"]
    assert (use["grade"], use["what"]) == (grade, "test registers") and "precaution" in [f["code"] for f in doc["findings"]]
    assert "0x450010 [precaution]" in run("code", "refs", path, "0x450010")
    assert "0x450010 [precaution]" in run("code", "function", path, hex(use["function"]))
    assert not any(r["what"] == "test registers" for r in report("code", "summary", path)["data"]["left_out_uses"])


def test_live_access_to_the_precaution_registers_stays_refused():
    for at in (0x103380, 0x10338D, 0x170200):
        assert leftout.register(at)[1] == leftout.CAUTION and protected.register_refusal(at)
    assert protected.register_refusal(0x103400) is None


@counts
def test_calls_into_a_left_out_area_are_counted(demo):
    path, at = demo
    doc = report("code", "summary", path)
    (row,) = doc["data"]["left_out_calls"]
    assert row["uses"] >= 1 and row["grade"] == leftout.COPY and "left-out-calls" in [f["code"] for f in doc["findings"]]
    f = report("code", "function", path, hex(at["greet"]))
    assert f["data"]["function"]["left_out_calls"][0]["uses"] >= 1


@built
def test_an_older_module_still_works_and_says_what_is_missing(demo, monkeypatch):
    path, _ = demo
    new = codescan._native.code_scan

    class Older:
        @staticmethod
        def code_scan(*args):
            return {k: v for k, v in new(*args).items() if k != "calls_closed"}

    monkeypatch.setattr(codescan, "_native", Older)
    doc = report("code", "summary", path)
    (line,) = [f["message"] for f in doc["findings"] if f["code"] == "left-out-calls"]
    assert "older than this command" in line and codescan.BUILD in line and doc["data"]["left_out_calls"] is None


# -- every command says it -----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("command", [
    "toolchain", "tables list", "tables compare", "app-strings list", "app-strings menu", "fald info", "picture export", "names transfer", "resources", "components",
    "strings list", "strings get", "strings check", "strings export", "font map", "extract", "impact", "list", "map", "triage", "where zz", "compare partitions",
    "compare summary", "compare report", "osd render", "edid"])
def test_every_reading_command_says_what_it_left_out(monkeypatch, tmp_path, command):
    data = synthetic.build_image()
    area = protected.Range("t", "t", "hdcp", "image", "app-offset", "area", 0x100, 0x140, "test")
    list_it(monkeypatch, data, [area])
    path, index, executed = save(tmp_path, data), tmp_path / "index.tsv", tmp_path / "executed.json"
    index.write_text("address\tsize\tname\tsubsystem\n0x00200100\t64\tclosed_one\tx\n0x00200200\t256\topen_one\tx\n")
    executed.write_text('{"keys": [[2111504, "0000"]]}')
    more = {"tables compare": [path], "compare partitions": [path], "compare summary": [path], "compare report": [path, "--format", "md"], "strings get": ["1"],
            "strings export": ["--format", "csv", "--out", tmp_path / "s.csv"], "extract": ["--out", tmp_path / "x"], "osd render": ["--out-dir", tmp_path / "o"],
            "picture export": ["--format", "json", "--out-dir", tmp_path / "p"], "impact": ["--patched", path, "--no-run", "--executed-from", executed]}
    args = ["names", "transfer", "--from", path, "--to", path, "--index", index] if command == "names transfer" else \
        ["where", "zz-not-there", path] if command == "where zz" else [*command.split(), path, *more.get(command, [])]
    r = runner.invoke(app, [str(a) for a in args])
    assert r.exit_code in (0, 1), r.output
    assert "left out" in r.stdout and "precaution" in r.stdout
    if command == "names transfer":
        assert "1 row(s) of the index lie in left-out areas" in r.stdout


def test_the_closed_area_reaches_no_application_reader(monkeypatch, tmp_path):
    """The finders of `tables`, `app-strings`, `picture`, `fald`, `osd` get zeros there; the hash and `menu-import` get the file's bytes."""
    from mstarfw.formats import tables as T
    from mstarfw.image import fald

    data = synthetic.build_image()
    list_it(monkeypatch, data, [protected.Range("t", "t", "hdcp", "image", "app-offset", "area", 0x100, 0x140, "test")])
    got = T.application_for_reading(data)
    assert not any(got.clean[0x100:0x140]) and any(got.data[0x100:0x140]) and got.data == FirmwareImage.parse(data).app.content
    assert fald.application_of(data).app == got.clean
    from mstarfw.commands import app_strings

    path = save(tmp_path, data)
    assert app_strings._app(path, None) == got.clean and app_strings._read(path, None)[0] == got.clean and app_strings._read(path, None, whole=True)[0] == got.data

"""`image.leftout`: `code`, `where` and `ghidra prepare` skip the same areas of the application and say so. Made-up images only."""

import csv
import json

import pytest
from typer.testing import CliRunner

import aeonasm
from mstarfw import protected, protected_layout, synthetic
from mstarfw.cli import app
from mstarfw.image import codescan, leftout, search
from mstarfw.image.leftout import CAUTION, COPY, Area
from mstarfw.image.model import FirmwareImage

runner = CliRunner()
built = pytest.mark.skipif(not hasattr(codescan._native, "code_scan"), reason="mstar_native with code_scan is not built (see mstar-py/README.md)")
WORDS = f"left out by mstarfw: {COPY} (code that passes HDCP messages)"


@pytest.fixture()
def demo(tmp_path, monkeypatch):
    """The demo program with one function and one text closed: (path, labels)."""
    data, at = aeonasm.demo_image()
    text = at["hello"] - aeonasm.BASE
    ranges = [protected.Range("t", "t", "hdcp", "image", "ap-code", "code", at["print"], at["choose"], "test", tag="[C]"),
              protected.Range("t", "t", "hdcp", "image", "app-offset", "text", text, text + 19, "test"),
              protected.Range("t", "t", "dangerous", "image", "app-offset", "open", 0x40, 0x50, "test")]
    monkeypatch.setattr(protected_layout, "match", lambda data: ("t", ranges, []))
    path = tmp_path / "demo.bin"
    path.write_bytes(data)
    return path, at


def run(*args, code=0):
    r = runner.invoke(app, [str(a) for a in args])
    assert r.exit_code == code, r.output
    return r.stdout


def report(*args, code=0):
    return json.loads(run(*args, "--json", code=code))


def app_rows(rows):
    return [(r["address"], r["bytes"], r["grade"], r["what"]) for r in rows if r["in"] == "application"]


@built
def test_the_three_commands_skip_the_same_areas_and_say_the_same(demo, tmp_path):
    path, at = demo
    want = [(at["print"], at["choose"] - at["print"], COPY, "code that passes HDCP messages"),
            (at["hello"], 19, CAUTION, "recorded as protected, use not confirmed")]
    reports = [report("code", "summary", path), report("where", "HELLO", path, code=1), report("ghidra", "prepare", path, "--out-dir", tmp_path / "g")]
    for doc in reports:
        rows = doc["data"]["left_out"] if "left_out" in doc["data"] else doc["data"]["images"][0]["left_out"]
        assert app_rows(rows) == want, doc["command"]
        (line,) = [f["message"] for f in doc["findings"] if f["code"] == "left-out"]
        assert f"1 {COPY} (" in line and "bytes" in line
        (section,) = [s for s in doc["sections"] if "Left out by mstarfw" in s["title"]]
        assert [r[4] for r in section["tables"][0]["rows"] if r[0] == "application"] == [COPY, CAUTION]
    assert "Left out by mstarfw" in run("where", "HELLO", path, code=1)  # the text output too


def test_where_does_not_search_or_match_a_blanked_area(demo):
    path, at = demo
    img = FirmwareImage.read(path)
    region = search.regions(img)[0]
    lo, hi = at["hello"] - aeonasm.BASE, at["hello"] - aeonasm.BASE + 19
    assert not any(region.data[lo:hi]) and any(img.app.content[lo:hi])
    zeros = search.search_regions([region], search.parse_query("hex:0000"), max_hits=10**6)
    assert zeros and not any(h.offset < hi and lo < h.offset + 2 for h in zeros)  # the zeros are not the firmware's
    assert search.search_regions([region], search.parse_query("Goodbye"))


def test_where_never_calls_a_skipped_search_a_plain_no(demo):
    path, _ = demo
    doc = report("where", "HELLO", path, code=1)
    (line,) = [f["message"] for f in doc["findings"] if f["code"] == "no-match"]
    assert "left out and not searched, so it may still be in the file" in line
    assert doc["data"]["images"][0]["not_covered"][0].startswith("partition d000")
    assert "no match in what was searched" in run("where", "HELLO", path, code=1)


def test_where_says_that_an_address_is_left_out(demo):
    path, at = demo
    for query, mode, words in ((at["print"], "runtime", WORDS), (at["print"] - aeonasm.BASE, "app", WORDS), (0x10, "file", f"left out by mstarfw: {CAUTION} (boot code")):
        doc = report("where", hex(query), path, "--addr", mode, code=1)
        assert [f["code"] for f in doc["findings"]] == ["left-out"], doc["findings"]
        assert words in doc["findings"][0]["message"]
        assert doc["data"]["images"][0]["location"]["left_out"]["grade"] in leftout.GRADES
    img = FirmwareImage.read(path)
    before = search.locate(img, at["print"] - 8)
    assert "left_out" not in before and search.bytes_at(img, before) is None and search.bytes_at(img, before, 8)
    assert report("where", hex(at["greet"]), path)["findings"] == []


def test_comparing_an_address_across_images_reports_the_gaps(demo):
    path, at = demo
    doc = report("where", hex(at["greet"]), path, path)
    assert len(app_rows(doc["data"]["images"][1]["left_out"])) == 2


def test_ghidra_gets_zeros_with_a_label_and_a_comment(demo, tmp_path):
    path, at = demo
    out = tmp_path / "g"
    run("ghidra", "prepare", path, "--out-dir", out)  # without an index: the marks must be there all the same
    blob, plan, mm = (out / "aeon_main_app.bin").read_bytes(), json.loads((out / "ghidra_plan.json").read_text()), json.loads((out / "memory_map.json").read_text())
    plain = FirmwareImage.read(path).app.content
    lo, hi = at["print"] - aeonasm.BASE, at["choose"] - aeonasm.BASE
    assert not any(blob[lo:hi]) and blob[:lo] == plain[:lo] and len(blob) == len(plain)
    assert plan["left_out"][0] == {"start": at["print"], "size": hi - lo, "label": f"left_out_{at['print']:08x}", "comment": WORDS}
    assert (mm["left_out"][0]["address"], mm["left_out"][0]["comment"], mm["left_out"][0]["content_here"]) == (at["print"], WORDS, "zeros")
    script = (out / "GhidraApply.java").read_text()
    assert 'getAsJsonArray("left_out")' in script and "createLabel(" in script and "setPlateComment(" in script
    assert "GhidraApply.java" in (out / "run_ghidra_headless.sh").read_text().split("-postScript")[1]


@built
def test_the_function_list_marks_the_areas_and_ghidra_makes_no_function_there(demo, tmp_path):
    path, at = demo
    tsv = tmp_path / "s.tsv"
    assert "2 row(s) that mark left-out areas" in run("code", "starts", path, "--tsv", tsv)
    row = next(r for r in csv.DictReader(tsv.read_text().splitlines(), delimiter="\t") if int(r["runtime"], 16) == at["print"])
    assert (row["name"], row["detail"]) == (f"left_out_{at['print']:08x}", WORDS)
    doc = report("ghidra", "prepare", path, "--index", tsv, "--out-dir", tmp_path / "g")
    assert doc["data"]["functions_left_out"] == 2 and "functions-left-out" in [f["code"] for f in doc["findings"]]
    planned = {f["run"] for f in json.loads((tmp_path / "g" / "ghidra_plan.json").read_text())["functions"]}
    assert at["greet"] in planned and not planned & {at["print"], at["hello"]}


@built
def test_code_counts_the_references_it_does_not_list(demo, monkeypatch):
    path, at = demo
    s = report("code", "summary", path)
    (uses,) = [r for r in s["data"]["left_out_uses"] if r["grade"] == CAUTION]
    assert uses["uses"] >= 1
    f = report("code", "function", path, hex(at["greet"]))
    assert sum(r["uses"] for r in f["data"]["function"]["left_out_uses"]) >= 1
    lines = [x["message"] for x in f["findings"] if x["code"] == "left-out-uses"]
    assert len(lines) == 2 and "in this function" in lines[0] and "not listed" in lines[1]
    # a register: 0x450010 is working memory in the demo; close it for this test
    monkeypatch.setattr(leftout, "_registers", lambda: ((0x450010, 0x450011, "test registers", COPY),))
    s = report("code", "summary", path)
    assert {"uses": 1, "grade": COPY, "what": "test registers"} in s["data"]["left_out_uses"]
    assert "test registers" in run("code", "summary", path)


@built
def test_code_says_why_it_refuses_an_address(demo):
    path, at = demo
    for command in ("refs", "function"):
        doc = report("code", command, path, hex(at["print"]), code=3)
        assert COPY in doc["error"]["message"] and "left out by mstarfw and not searched" in doc["error"]["message"]
    doc = report("code", "refs", path, "HELLO", code=1)
    assert "left out and not searched" in next(f["message"] for f in doc["findings"] if f["code"] == "no-text")


def test_every_closed_register_has_a_grade():
    """The grades cover exactly what the protected-domain data closes: nothing more, nothing less."""
    closed = {h for r in protected.register_refusals() for h in range(r.start, r.end)}
    assert closed == {h for lo, hi, _, _ in leftout._registers() for h in range(lo, hi)}
    assert leftout.register(0x103300)[1] == leftout.register(0x100E80)[1] == leftout.register(0x10338E)[1] == COPY
    assert leftout.register(0x103380)[1] == leftout.register(0x10338D)[1] == leftout.register(0x170200)[1] == CAUTION
    assert leftout.register(0x103400) is None


def test_a_partition_known_only_by_its_number_is_a_precaution():
    img = FirmwareImage.parse(synthetic.build_image({0x817: b"x" * 40, 0x827: b"y" * 40}))
    closed = leftout.partitions(img)
    assert {closed[i][1] for i in (0x109, 0x817, 0x827)} == {CAUTION}
    assert "known only by its number" in closed[0x817][0] and leftout.END_MARKER not in closed


@pytest.mark.parametrize("ident,klass,state,tag,role,want", [
    (0x109, "P2", "protected", "[C]", "secure-r2-firmware", COPY), (0x107, "P2", "protected", "[I]", "secure-r2-firmware", CAUTION),
    (0x817, "G5", "general", "[I]", "key-container", CAUTION)])
def test_the_record_of_a_partition_decides_its_grade(ident, klass, state, tag, role, want):
    from mstarfw.classification import Classification

    c = Classification.__new__(Classification)
    object.__setattr__(c, "klass", klass)
    object.__setattr__(c, "state", state)
    r = protected.Range("t", "t", "hdcp", "partition", "flash", f"{ident:04x}", 0, 8, "test", tag=tag, role=role, classification=c)
    what, grade = leftout.partition_words(ident, r)
    assert grade == want and ("on this monitor, not opened by this command" in what) == (state == "general") and "only because of its number" not in what


def test_the_layout_table_does_not_deny_the_menu_partitions_it_lists():
    """0817 and 0827 are a small set beside the menu: listed, and not called missing."""
    from mstarfw.commands.triage import _where_notes

    def notes(*rows, text=1):
        layout = [{"part": p, "kind": k, "holds": "x"} for p, k in rows]
        return " / ".join(_where_notes({"layout": layout, "text": {"coded_strings": text, "language_tables": 0}}))

    both = notes(("0817", "mst-bitmaps"), ("0827", "mst-strings"))
    assert "partition 0817 is a small set of menu pictures" in both and "0827 is a small second set" in both and "no menu" not in both
    assert "0827" not in notes(("0820", "mst-strings"), ("0827", "mst-strings")) and "no menu picture partition" in notes(("0817", None))
    assert notes(("0810", "mst-bitmaps"), ("0820", "mst-strings")) == ""


def test_words_and_sums():
    a, b = Area("file", 0, 10, "x", CAUTION), Area("file", 5, 20, "y", COPY)
    assert leftout.summary([a, b]).startswith("2 areas left out, 20 bytes: 1 copy protection (identified by what it does), 1 precaution (")
    assert leftout.tail([]) == "" and "was left out" in leftout.tail([a])
    assert "does not prove" in leftout.summary([])


@pytest.mark.needs_dump
def test_the_dell_application(dell_bytes):
    img = FirmwareImage.parse(dell_bytes)
    areas = leftout.of_image(img)
    assert len(areas) == 6 and sum(a.size for a in areas) == 1272 and {a.grade for a in areas} == {COPY}

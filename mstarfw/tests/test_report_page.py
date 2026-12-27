"""`mstarfw report`: the page to keep, the page to share, and a section that fails. Made-up images only; the real files are optional."""

import hashlib
import html
import json
import re
import zipfile
from html.parser import HTMLParser

import pytest
from typer.testing import CliRunner

import aeonasm
from imagelib import DELL, REPO
from mstarfw import protected, protected_layout, synthetic
from mstarfw.cli import app
from mstarfw.codecs.resources import StringContainer
from mstarfw.image import codescan, edit, fald, leftout, report_html, report_page, report_sections, report_share, report_source
from mstarfw.image.model import FirmwareImage
from test_edid import make_edid

runner = CliRunner()
IDS = [s.ident for s in report_sections.SPECS]
TAG = "<script>alert('x')</script>"
SERIAL, MENU, MODEL, NAME = "SN8842KQ77", "Planted menu words", "PLANTMODEL", "PLANTNAME"
CLOSED = b"CLOSED-WORDS-1234"
NATIVE = hasattr(codescan._native, "code_scan")


def edid_with_serial() -> bytes:
    b = bytearray(make_edid(name=NAME))
    b[90:108] = b"\0\0\0\xff\0" + (SERIAL + "\n").encode().ljust(13)
    b[127] = (-sum(b[:127])) % 256
    return bytes(b)


def strings() -> bytes:
    texts = [(t + "\0").encode("utf-16le") for t in (MENU, TAG, "Brightness")]
    return StringContainer(b"MST\0" + bytes(60), bytes(12), 0, [texts, texts]).serialise()


def planted_image(tail: int = 0) -> bytes:
    program, _ = aeonasm.assemble(aeonasm.DEMO.read_text())
    caps = f"prot(monitor)type(lcd)model({MODEL}<script>)cmds(01 02 03)vcp(10 12 14)mccs_ver(2.1)\0".encode()
    whole = program + edid_with_serial() + bytes(64) + caps + bytes(64) + b"FW/ PLANTVERSION\0" + CLOSED + bytes(64)
    parts = {0x110: synthetic.make_font(0), 0x810: synthetic.make_bitmaps(), 0x817: b"KEYWORDS" * 20, 0x816: b"KEYWORDS" * 21, 0x820: strings()}
    img = edit.replace_application(FirmwareImage.parse(synthetic.build_image(parts, tail=tail)), whole).image.to_bytes()
    return img


@pytest.fixture(scope="module")
def data():
    return planted_image()


@pytest.fixture()
def planted(data, tmp_path):
    path = tmp_path / "private-person" / "PLANTFILE <b>.bin"
    path.parent.mkdir()
    path.write_bytes(data)
    return path


def run(path, *more, code=0, out=None):
    out = out or path.parent / "page.html"
    r = runner.invoke(app, ["report", str(path), "--out", str(out), "--json", *more])
    assert r.exit_code == code, (r.output, r.exception)
    doc = json.loads(r.stdout)
    return out.read_text("utf-8"), {s["id"]: s["state"] for s in doc["data"]["sections"]}


class Tags(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.tags, self.attrs, self.ids, self.links = set(), set(), [], []
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.attrs |= {k for k, _ in attrs}
        self.ids += [v for k, v in attrs if k == "id"]
        self.links += [v for k, v in attrs if k in ("href", "src")]


def words(page: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", page))


# -- the page to keep ---------------------------------------------------------------------------------------------------------


def test_the_page_shows_every_section_and_what_was_planted(planted):
    page, states = run(planted)
    assert list(states) == IDS and "failed" not in states.values()
    text = words(page)
    for w in (MENU, MODEL, NAME, "Brightness", "PLANTVERSION", *leftout.GRADES.values(), "precaution"):
        assert w in text, w
    assert hashlib.sha256(planted.read_bytes()).hexdigest() in text
    assert SERIAL not in page  # not even here: only that there is one
    for ident in ("0109", "0816", "0817"):  # closed by their number
        assert re.search(rf"partition {ident}\s+Left out by mstarfw\s+0x[0-9a-f]+", text), ident
    assert "KEYWORDS" not in page and "SECURE-R2-MARK" not in page and "SECRET-PM-CODE" not in page


@pytest.mark.parametrize("share", [[], ["--share"]])
def test_a_tag_from_the_firmware_is_never_html_and_nothing_is_loaded(planted, share):
    page, _ = run(planted, *share)
    t = Tags(page)
    assert not t.tags & {"script", "b", "img", "link", "iframe", "object", "form"}
    assert not {a for a in t.attrs if a.startswith("on")}
    assert all(x.startswith("#") for x in t.links) and "url(http" not in page and "@import" not in page
    assert "default-src &#x27;none&#x27;" in page
    assert (html.escape(TAG) in page) is (not share)  # shown as text, or not at all
    assert len(t.ids) == len(set(t.ids)) and {x[1:] for x in t.links} <= set(t.ids)


def test_every_kind_of_item_is_escaped():
    P, bad = report_page, "<script>\x1b\u202e\"'"
    items = [P.Facts([P.Row(bad, bad, bad)]), P.Grid(bad, [bad], [[bad]]), P.Text(bad), P.Lines(bad, [bad]), P.Map([P.Piece("part", bad, 0, 1 << 20)], 1 << 20)]
    sec = P.Section("x", bad, bad, P.SHOWN, bad, items, [P.Step(bad, bad)])
    page = report_html.render(P.Page(bad, [bad], [sec, P.Section("y", bad, bad, P.FAILED, bad)]), bad)
    assert "script" not in Tags(page).tags and "\x1b" not in page and "\u202e" not in page
    assert page.count("&lt;script&gt;\\x1b\\u202e&quot;&#x27;") >= 15


# -- the page to share --------------------------------------------------------------------------------------------------------


def assert_nothing_private(page: str, path):
    low = words(page).lower() + page.lower()
    for w in (SERIAL, "8842", MENU, "planted", MODEL, NAME, "PLANTVERSION", "alert(", "KEYWORDS", "2022", str(path.parent.parent), path.parent.name, path.stem):
        assert w.lower() not in low, w


def test_a_shared_page_has_none_of_it(planted):
    page, states = run(planted, "--share")
    assert list(states) == IDS and "failed" not in states.values()
    assert_nothing_private(page, planted)
    text = words(page)
    assert hashlib.sha256(planted.read_bytes()).hexdigest() in text  # proven to be an update file
    assert f"{planted.stat().st_size:,}" in text and re.search(r"Codes the file lists\s+3\b", text)


@pytest.mark.parametrize("make", [lambda d: d.ljust(16 << 20, b"\xff"), lambda d: d + b"\xff" * 64 + b"unit data", lambda d: d + bytes(8 << 20),
                                  lambda d: d[:-1] + bytes([d[-1] ^ 1])],
                         ids=["whole chip", "something behind it", "too large", "checksum wrong"])
def test_a_shared_page_of_a_flash_copy_has_no_hash(data, tmp_path, make):
    """A copy of a chip, and every file that cannot be told from one."""
    path = tmp_path / "copy.bin"
    path.write_bytes(make(data))
    page, states = run(path, "--share")
    hashes = {hashlib.sha256(path.read_bytes()).hexdigest(), hashlib.sha256(data).hexdigest()}
    assert states["what"] == "shown" and not re.search(r"[0-9a-f]{12}", words(page)) and not any(h[:12] in page for h in hashes)
    assert "No hash is given" in page
    assert "SHA-256" in run(path, out=tmp_path / "own.html")[0]


def test_update_file_or_copy(data):
    kind = report_source.kind_of
    assert kind(data) == kind(data + b"\xff" * 99) == report_source.UPDATE
    assert kind(data.ljust(16 << 20, b"\xff")) == report_source.DUMP
    trailer = b"MODEL\0V1\x002020-01-02 03:04\x00AB12\x00" + b"0123456789abcdef" * 8  # the shape of a Dell update
    assert kind(data + trailer) == report_source.UPDATE
    assert kind(data + trailer + b"\0unit") == kind(data + b"unit") == kind(b"no image") == report_source.UNPROVEN


def test_the_shared_page_does_not_say_what_is_behind_the_firmware(data, tmp_path):
    """In a copy of a chip a monitor's own settings lie there: two copies that differ only there give the same page."""
    pages = []
    for n, fill in enumerate((b"\xff", b"settings of one unit ")):
        path = tmp_path / f"{n}.bin"
        path.write_bytes((data + b"\xff" * 64 + fill * 4096).ljust(16 << 20, b"\xff"))
        pages.append(run(path, "--share", out=tmp_path / f"{n}.html")[0])
    assert pages[0] == pages[1]


@pytest.mark.parametrize("name,value", [("size", "12"), ("size", True), ("size", -1), ("sha256", "x" * 64), ("chip", "MST9U4 of me"), ("chip", "MST9U4\n"), ("family", "me"),
                                        ("case", TAG), ("serial", 5), ("edids", SERIAL), ("condition", "whole\n")])
def test_a_value_that_is_not_on_the_list_is_refused(name, value):
    safe = report_share.Safe()
    with pytest.raises(ValueError):
        safe.put(**{name: value})
    assert not safe.values


@pytest.mark.parametrize("table,row", [("map", ("part", "me", 0, 1, None, None, 0)), ("map", ("part", "0110", 0, 1)), ("names", ("x",)), ("monitors", ("my-own", "boots"))])
def test_a_row_that_is_not_on_the_list_is_refused(table, row):
    safe = report_share.Safe()
    with pytest.raises(ValueError):
        safe.add(table, *row)
    assert not safe.tables


def test_the_monitors_that_may_be_named_are_those_with_a_page():
    pages = {p.stem for p in (REPO / "docs/monitors").glob("*.md")} - {"index", "compared", "edids"}  # not about one monitor
    if pages:
        assert pages | {"dell-up2718q"} == set(report_share.MONITORS)


# -- a section that fails, and files of other kinds ---------------------------------------------------------------------------


@pytest.mark.parametrize("share", [[], ["--share"]])
def test_a_failing_section_says_so_and_the_others_are_written(planted, monkeypatch, share):
    def broken(*_):
        raise KeyError(f"{planted} {SERIAL}")

    monkeypatch.setattr(fald, "find_configs", broken)
    page, states = run(planted, *share, code=1)
    assert states["dimming"] == "failed" and [k for k, v in states.items() if v == "failed"] == ["dimming"]
    assert "This section could not be made" in page and (("KeyError" in page) is (not share))
    if share:
        assert_nothing_private(page, planted)


def test_without_the_compiled_module_the_section_says_so(planted, monkeypatch):
    monkeypatch.setattr(codescan, "_native", None)
    page, states = run(planted)
    assert states["code"] == "not available" and "mstar_native" in page
    page, states = run(planted, "--share", out=planted.parent / "s.html")
    assert states["code"] == "not available" and str(planted.parent.name) not in page


@pytest.mark.parametrize("name,content,code", [("a.txt", b"private words of mine\n" * 9, 4), ("b.bin", bytes(range(1, 256)) * 40, 0), ("c.bin", b"", 4),
                                                ("d.bin", b"\x01\x02RTD2739 V1.0.4 private\x00\xfe" + bytes(range(256)) * 9, 0)])
@pytest.mark.parametrize("share", [[], ["--share"]])
def test_files_that_are_not_from_this_chip_family(tmp_path, name, content, code, share):
    path = tmp_path / name
    path.write_bytes(content)
    page, states = run(path, *share, code=code)
    assert states["what"] == "shown" and "failed" not in states.values()
    assert {states[k] for k in ("map", "parts", "menu", "codes", "dimming", "code", "project", "not-read")} == {"does not apply"}
    if share:
        assert "private" not in page and not re.search(r"[0-9a-f]{64}", page)


def test_a_damaged_image_and_a_zip(data, tmp_path):
    cut = tmp_path / "cut.bin"
    cut.write_bytes(data[: len(data) - 3000])
    page, states = run(cut, out=tmp_path / "1.html")
    assert "failed" not in states.values() and "cut short" in page
    packed = tmp_path / "fw.zip"
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("private-name.bin", data)
    page, states = run(packed, "--share", out=tmp_path / "2.html")
    assert states["code"] == ("shown" if NATIVE else "not available")
    assert {v for k, v in states.items() if k != "code"} - {"nothing found"} == {"shown"}
    assert hashlib.sha256(data).hexdigest() in page and hashlib.sha256(packed.read_bytes()).hexdigest() not in page and "private-name" not in page


# -- closed areas, files ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("share", [[], ["--share"]])
def test_closed_areas_stay_closed_and_are_listed(planted, monkeypatch, share):
    content = FirmwareImage.read(planted).app.content
    at = content.index(CLOSED)
    lo, hi = content.index(MODEL.encode()) - 40, at + len(CLOSED)  # the capability text and the words behind it
    ranges = [protected.Range("t", "t", "hdcp", "image", "app-offset", "text", lo, hi, "test")]
    monkeypatch.setattr(protected_layout, "match", lambda data: ("t", ranges, []))
    page, states = run(planted, *share)
    text = words(page)
    assert MODEL not in text and "PLANTVERSION" not in text and "CLOSED-WORDS" not in text
    assert not re.search(r"Codes (it|the file) lists\s+3", text)
    assert f"{lo:#x}" in text and f"{hi - lo:,}" in text and states["not-read"] == "shown"


def test_an_existing_file_is_kept_unless_forced_and_the_firmware_always(planted):
    page = planted.parent / "page.html"
    page.write_text("mine")
    args = ["report", str(planted), "--out"]
    r = runner.invoke(app, [*args, str(page)])
    assert r.exit_code == 3 and "--force" in r.stderr and page.read_text() == "mine"
    assert runner.invoke(app, [*args, str(page), "--force", "--quiet"]).exit_code == 0 and page.read_text().startswith("<!DOCTYPE html>")
    before = planted.read_bytes()
    link = planted.parent / "link.html"
    link.symlink_to(planted)
    for target in (planted, link):
        r = runner.invoke(app, [*args, str(target), "--force"])
        assert r.exit_code == 3 and "firmware file itself" in r.stderr and planted.read_bytes() == before
    assert runner.invoke(app, [*args, str(planted.parent), "--force"]).exit_code == 3


@pytest.mark.needs_dump
def test_a_real_dump_is_shared_without_what_is_its_own(tmp_path):
    page, states = run(DELL, "--share", out=tmp_path / "p.html")
    assert "failed" not in states.values() and not re.search(r"[0-9a-f]{12}", words(page))
    assert report_source.kind_of(DELL.read_bytes()) == report_source.DUMP


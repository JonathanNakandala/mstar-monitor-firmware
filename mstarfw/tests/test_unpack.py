"""The container unpackers and the triage command, on SYNTHETIC containers built at run time (no vendor bytes).

xar/.pkg, cpio, gzip, zip, an exe-like prefix before a ZIP, 7z (local 7zz, skipped when absent) and a UPG3-like file are built here.
The refusals (traversal, absolute names, symlinks, bombs), the tolerated table quirks and the triage JSON are checked. The tests on the
real UP3218K package and the XPS 2720 image skip with a message when those library files are absent.
"""

from __future__ import annotations

import gzip
import io
import json
import shutil
import struct
import subprocess
import zipfile
import zlib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core import containers, tablequirks
from mstarfw.core.checksums import crc32_boot
from mstarfw.image import layout, lint
from mstarfw.image import triage as tri
from mstarfw.image import triage_image as ti
from mstarfw.image.model import FirmwareImage
from mstarfw.unpack import cpio, sevenzip, upg3, xar, zipx
from mstarfw.unpack.limits import Limits, UnpackError, inflate, name_problem
from mstarfw.unpack.walk import classify

REPO = Path(__file__).resolve().parents[2]
runner = CliRunner()


# ---- builders (synthetic) ------------------------------------------------------------------------------------------

def make_xar(files: dict[str, bytes], extra: str = "") -> bytes:
    heap, tree = b"", {}
    for name, blob in files.items():
        z = zlib.compress(blob)
        node = tree
        parts = name.split("/")
        for d in parts[:-1]:
            node = node.setdefault(d, {})
        node[parts[-1]] = (f"<data><offset>{len(heap)}</offset><length>{len(z)}</length><size>{len(blob)}</size>"
                           "<encoding style='application/x-gzip'/></data>")
        heap += z

    def xml(t: dict) -> str:
        return "".join(f"<file id='1'><name>{k}</name><type>directory</type>{xml(v)}</file>" if isinstance(v, dict)
                       else f"<file id='1'><name>{k}</name><type>file</type>{v}</file>" for k, v in t.items())

    toc = f"<xar><toc>{xml(tree)}{extra}</toc></xar>".encode()
    ztoc = zlib.compress(toc)
    return struct.pack(">4sHHQQI", b"xar!", 28, 1, len(ztoc), len(toc), 1) + ztoc + heap


def odc(name: str, blob: bytes, mode: int = 0o100644) -> bytes:
    nm = name.encode() + b"\0"
    return b"070707" + b"000000" * 2 + f"{mode:06o}".encode() + b"000000" * 4 + b"00000000000" + f"{len(nm):06o}".encode() + f"{len(blob):011o}".encode() + nm + blob


def make_cpio(files: dict[str, bytes], modes: dict[str, int] | None = None) -> bytes:
    return b"".join(odc(n, b, (modes or {}).get(n, 0o100644)) for n, b in files.items()) + odc("TRAILER!!!", b"", 0)


def two_copies() -> bytes:
    a = synthetic.build_image()
    return a + a


def make_upg3(payload: bytes, manifest_len: int = 64) -> bytes:
    return b"UPG3" + struct.pack("<II", 2, manifest_len) + bytes((i * 7 + 3) & 0xFF for i in range(manifest_len)) + payload


def make_pkg(upg: bytes) -> bytes:
    payload = gzip.compress(make_cpio({"M1/test.upg": upg, "cert.dat": b"\x01" * 26, "doc.txt": b"hello"}))
    return make_xar({"Distribution": b"<x/>", "Comp.pkg/Payload": payload})


def quirk_image() -> bytes:
    """A synthetic image whose table carries a placeholder row and a header-carried-length partition BEFORE the last row."""
    data = bytearray(synthetic.build_image())
    t = containers.find_table(bytes(data))
    n = struct.unpack_from(">H", data, t + 12)[0]
    rows = [bytes(data[t + 14 + 11 * i:t + 25 + 11 * i]) for i in range(n)]
    raw = zlib.compressobj(9, zlib.DEFLATED, -15)
    stream = raw.compress(b"logo animation " * 400) + raw.flush()
    at = len(data)
    q1 = struct.pack(">HIIB", 0x7777, tablequirks.UNSET, tablequirks.UNSET, 0xCC)
    q2 = struct.pack(">HIIB", 0x0881, at, tablequirks.UNSET, 0xCC)
    rows = rows[:-1] + [q1, q2] + rows[-1:]
    struct.pack_into(">H", data, t + 12, len(rows))
    for i, r in enumerate(rows):
        data[t + 14 + 11 * i:t + 25 + 11 * i] = r
    struct.pack_into(">I", data, t + 14 + 11 * len(rows), 0xF000CCCC)
    prefix, desc = 0x30080, 0x10000
    d = struct.unpack_from("<12I", data, desc)
    struct.pack_into("<I", data, desc + 20, crc32_boot(bytes(data[prefix:d[3]])))  # the table is inside the checked range
    struct.pack_into(">I", data, d[8], crc32_boot(bytes(data[:d[8]])))
    return bytes(data) + struct.pack(">I", len(stream)) + b"\x04" + bytes(7) + bytes.fromhex("12345678") + stream


# ---- limits and names ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["../x", "a/../../x", "/etc/passwd", "C:\\x", "a\\..\\b", "", "a\0b"])
def test_bad_names(name):
    assert name_problem(name)


def test_good_names():
    assert name_problem("a/b/c.bin") is None and name_problem("./a") is None


def test_gzip_bomb_refused():
    bomb = gzip.compress(bytes(40 << 20))
    with pytest.raises(UnpackError, match="bomb|limit"):
        inflate(bomb, Limits(max_member=64 << 20, ratio_floor=1 << 20, max_ratio=100))
    with pytest.raises(UnpackError, match="limit"):
        inflate(bomb, Limits(max_member=1 << 20))


def test_truncated_gzip_refused():
    with pytest.raises(UnpackError, match="truncated"):
        inflate(gzip.compress(b"abc" * 1000)[:-12], Limits())


# ---- xar, cpio, zip, 7z, upg3 -------------------------------------------------------------------------------------

def test_xar_lists_and_hashes():
    ms = {m.name: m for m in xar.members(make_xar({"a.txt": b"one", "d/b.bin": b"two"}))}
    assert ms["a.txt"].data == b"one" and len(ms["d/b.bin"].sha256) == 64


def test_xar_traversal_and_symlink_refused():
    extra = "<file id='9'><name>..</name><type>file</type><data><offset>0</offset><length>0</length><size>0</size></data></file><file id='8'><name>ln</name><type>symlink</type></file>"
    ms = {m.name: m for m in xar.members(make_xar({"ok": b"x"}, extra))}
    assert ms["ok"].refused is None and ms[".."].refused and ms["ln"].refused and ms["ln"].data is None


def test_xar_dtd_refused():
    toc = b"<!DOCTYPE x [<!ENTITY a 'b'>]><xar><toc/></xar>"
    z = zlib.compress(toc)
    with pytest.raises(UnpackError):
        xar.members(struct.pack(">4sHHQQI", b"xar!", 28, 1, len(z), len(toc), 1) + z)


def test_xar_bomb_refused():
    with pytest.raises(UnpackError):
        xar.members(make_xar({"z": bytes(3 << 20)}), Limits(ratio_floor=1 << 20, max_ratio=50))


@pytest.mark.parametrize("builder", [make_cpio])
def test_cpio_members_and_refusals(builder):
    raw = builder({"a": b"1", "../b": b"2", "l": b"/etc"}, {"l": 0o120777})
    ms = {m.name: m for m in cpio.members(raw)}
    assert ms["a"].data == b"1" and ms["../b"].refused and ms["l"].refused and ms["l"].data is None


def test_zip_refusals_and_exe_prefix():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("good.bin", b"g" * 10)
        z.writestr("../evil", b"e")
        z.writestr("/abs", b"a")
        li = zipfile.ZipInfo("link")
        li.external_attr = (0o120777 << 16)
        z.writestr(li, b"/etc/passwd")
    raw = buf.getvalue()
    ms = {m.name: m for m in zipx.members(raw)}
    assert ms["good.bin"].data and ms["../evil"].refused and ms["/abs"].refused and ms["link"].refused and ms["link"].data is None
    exe = b"MZ" + bytes(2000) + raw
    assert zipx.sniff(exe) == "exe-zip" and classify(exe) == "exe-zip"
    assert [m.name for m in zipx.members(exe)][0] == "good.bin"


def test_zip_bomb_refused():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("z", bytes(4 << 20))
    with pytest.raises(UnpackError):
        zipx.members(buf.getvalue(), Limits(ratio_floor=1 << 20, max_ratio=100))


@pytest.mark.skipif(not (shutil.which("7zz") or shutil.which("7z")), reason="7zz not installed")
def test_7z_members(tmp_path):
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "x.bin").write_bytes(b"x" * 100)
    out = tmp_path / "t.7z"
    subprocess.run([sevenzip.tool(), "a", "-bd", str(out), str(tmp_path / "in" / "x.bin")], check=True, capture_output=True)
    ms = sevenzip.members(out.read_bytes())
    assert [m.name for m in ms] == ["x.bin"] and ms[0].data == b"x" * 100 and classify(out.read_bytes()) == "7z"


def test_upg3_splits_equal_copies_and_never_reads_manifest():
    img = synthetic.build_image()
    raw = make_upg3(img + img, 77)
    d = upg3.describe(raw)
    assert d["format_version"] == 2 and d["manifest_length"] == 77 and len(d["copies"]) == 2 and "not read" in d["manifest"]
    assert all(len(b) == len(img) for _, b in upg3.copies(raw))
    assert raw[12:12 + 77].hex() not in json.dumps(d)


def test_upg3_layout_is_lengths_and_offsets_only():
    img = synthetic.build_image()
    raw = make_upg3(img + img, 77)
    lay = upg3.layout(raw)
    assert lay["manifest_at"] == 12 and lay["manifest_end"] == 89 and lay["manifest_length_mod_16"] == 77 % 16
    assert lay["copy_offsets"] == [89, 89 + len(img)] and lay["copy_size_equal_split"] == len(img) and lay["tail_bytes"] == 0
    assert lay["payload_at_equals_manifest_end"] and lay["file_length"] == len(raw) and lay["copy_count"] == 2
    assert upg3.layout(make_upg3(b"\x00" * 5000))["copy_size_equal_split"] is None
    assert upg3.describe(raw)["layout"] == lay


def test_upg3_single_and_unknown_payload():
    img = synthetic.build_image()
    assert len(upg3.parse(make_upg3(img)).copies) == 1
    assert upg3.parse(make_upg3(b"\x00" * 5000)).copies == ()
    with pytest.raises(UnpackError):
        upg3.parse(b"UPG3" + struct.pack("<II", 2, 10 ** 6) + b"x")


# ---- the tolerated table quirks ------------------------------------------------------------------------------------

def test_quirk_rows_are_tolerated_with_info_naming_the_row():
    data = quirk_image()
    img = containers.parse_image(data)
    assert [q["kind"] for q in img.quirks] == ["placeholder", "header-length"] and 0x7777 not in img.partitions
    assert FirmwareImage.parse(data).to_bytes() == data  # an untouched image round-trips with the table rows as they were
    lay = layout.scan(data)
    infos = [n for n in lay.notes if n[1].startswith("table-row-")]
    assert len(infos) == 2 and all(n[0] == layout.INFO for n in infos) and "7777" in infos[0][2] and "0881" in infos[1][2]
    rep = lint.lint(data)
    assert not [f for f in rep.findings if f.code in ("part-packing", "trailer-position") and f.level == lint.FAIL]
    assert any(f.code == "part-0881" and f.level == lint.OK for f in rep.findings)


def test_resizing_with_a_header_carried_partition_is_refused():
    from mstarfw.core.errors import RefusedError
    from mstarfw.image import edit

    img = FirmwareImage.parse(quirk_image())
    old = img.part(0x110).content
    same = edit.replace_partition(img, 0x110, old)  # same content: nothing moves, so it is accepted
    assert same.image.to_bytes()
    bigger = edit.replace_partition(img, 0x110, old + b"x" * 5000, allow_resize=True)
    with pytest.raises(RefusedError, match="header-carried"):
        bigger.image.to_bytes()


def test_ordinary_image_has_no_quirks():
    assert containers.parse_image(synthetic.build_image()).quirks == ()
    assert "table_quirks" not in containers.describe(containers.parse_image(synthetic.build_image()))


# ---- triage -------------------------------------------------------------------------------------------------------

def test_triage_synthetic_pkg_explores_an_unregistered_image(tmp_path):
    f = tmp_path / "t.pkg"
    f.write_bytes(make_pkg(make_upg3(two_copies())))
    doc = tri.triage(f, repo=REPO)
    assert doc["schema"] == "mstarfw.triage/1" and doc["input"]["kind"] == "xar" and len(doc["images"]) == 2
    im = doc["images"][0]
    assert im["format"] == "mstar-image" and im["protected"]["payload_read"] is True and im["protected"]["basis"] == "rule"
    assert im["strings"]["app_inflated"] and im["layout"] and im["soc"]["grade"] in ("[C]", "[I]", "[U]")
    assert {r["id"] for r in im["table"]["rows"]} >= {"0109", "d000"} and any(r.get("protected_id") for r in im["table"]["rows"])
    names = {c["name"]: c for n in [doc["tree"]] for c in _flat(n)}
    assert names["cert.dat"]["sha256"] is None and names["doc.txt"]["sha256"]  # key-like name: listed, not hashed


def _flat(n):
    yield n
    for c in n.get("children", []):
        yield from _flat(c)


def test_triage_cli_json_and_out_dir(tmp_path):
    f = tmp_path / "t.pkg"
    f.write_bytes(make_pkg(make_upg3(two_copies())))
    r = runner.invoke(app, ["triage", str(f), "--json"])
    assert r.exit_code == 0, r.output
    doc = json.loads(r.stdout)
    assert doc["command"] == "triage" and doc["data"]["schema"] == "mstarfw.triage/1" and "_blobs" not in doc["data"]
    out = tmp_path / "o"
    r = runner.invoke(app, ["triage", str(f), "--out", str(out), "--json"])
    assert r.exit_code == 0 and (out / "triage.json").exists() and len(list(out.glob("*.bin"))) == 1  # the two identical copies share one name
    assert runner.invoke(app, ["triage", str(f), "--out", str(out), "--json"]).exit_code == 3  # never into a non-empty folder


def test_triage_text_and_missing_file(tmp_path):
    f = tmp_path / "t.zip"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("a.bin", synthetic.build_image())
    r = runner.invoke(app, ["triage", str(f), "--no-color"])
    assert r.exit_code == 0 and "container chain" in r.stdout and "not a listed file" in r.stdout and "next steps" in r.stdout
    assert runner.invoke(app, ["triage", str(tmp_path / "none.bin"), "--json"]).exit_code == 3


def test_masked_comparison_excludes_protected_spans():
    a = bytes([1]) * 4096 + bytes([9]) * 4096
    b = bytes([1]) * 4096 + bytes([7]) * 4096
    spans = [(4096, 8192, "x")]
    assert ti.compare(a, spans, b, spans)["equal_byte_ratio"] == 1.0  # the differing span is excluded, not compared
    assert ti.compare(a, [], b, [])["equal_byte_ratio"] == 0.5
    assert ti.masked(a, spans)[4096:8192] == bytes(4096)


# ---- real files (skip when absent) ---------------------------------------------------------------------------------

PKG = REPO / "firmware-library" / "Dell_UP3218K_FWUpdate_M2T204_Mac.pkg"
XPS = REPO / "firmware-library" / "extracted" / "xps2720" / "PIRELLI.BIN"


@pytest.mark.skipif(not PKG.exists(), reason=f"{PKG.name} not in the library (vendor package, not redistributed)")
def test_real_up3218k_package():
    doc = tri.triage(PKG, repo=REPO)
    assert doc["input"]["sha256"].startswith("8c041d709cde") and [i["sha256"][:12] for i in doc["images"]] == ["dc25f35062a5", "5b6a81d04eb8"]
    for im in doc["images"]:
        assert any(q == "placeholder" for q in im["table"]["quirks"]) and any(q == "header-length" for q in im["table"]["quirks"])
        assert im["protected"]["basis"] in ("image", "rule")
    assert not any("exec" in n.get("notes", []) for n in _flat(doc["tree"]))


@pytest.mark.skipif(not XPS.exists(), reason="the XPS 2720 image (firmware-library/extracted/xps2720) is not present")
def test_real_xps2720_is_structure_only():
    doc = tri.triage(XPS, repo=REPO)
    im = doc["images"][0]
    assert im["format"] == "raw-8051" and im["windows"] == 6 and im["protected"]["payload_read"] is False
    assert "strings" not in im and "nearest" not in im

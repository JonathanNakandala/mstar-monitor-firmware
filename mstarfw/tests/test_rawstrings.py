"""`mstarfw rawstrings` reads only classified-general regions. Synthetic images only, plus skip-if-absent library tests."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mstarfw import classification as cl
from mstarfw import protected, synthetic
from mstarfw.cli import app
from mstarfw.commands import rawstrings as cmd
from mstarfw.core import containers
from mstarfw.core.errors import RefusedError
from mstarfw.image import inputchip, layout
from mstarfw.image import library as lib
from mstarfw.image import rawstrings as rs
from test_classify import _Spy

runner = CliRunner()
FAMILY = "ktc-m27p20p"
OPEN = {0x110, 0x111, 0x120}  # ids this synthetic image carries that the baseline releases (G5)
PLANTED_OK = b"GENERAL-PARTITION-TEXT\0"
PLANTED_BAD = {0x817: b"HDCP-KEY-LOOKALIKE-817\0", 0x10F: b"PERIPHERAL-010F-PAYLOAD\0", 0xC002: b"UNKNOWN-C002-PAYLOAD\0", 0x827: b"SECURE-827-LOOKALIKE\0"}


def _image(ok: bytes = PLANTED_OK, extra_bad: dict | None = None) -> bytes:
    raw = {0x120: ok.ljust(64, b"\0"), **{k: v.ljust(64, b"\0") for k, v in {**PLANTED_BAD, **(extra_bad or {})}.items()}}
    return synthetic.build_image(raw_partitions=raw)


def _write(tmp: Path, name: str = "s.bin", data: bytes | None = None) -> Path:
    p = tmp / name
    p.write_bytes(_image() if data is None else data)
    return p


def _run(*args):
    return runner.invoke(app, ["rawstrings", *[str(a) for a in args]])


def _dump(tmp: Path, *args, name="out.txt", fmt="text") -> tuple[object, str]:
    out = tmp / name
    r = _run(*args, "--as", fmt, "-o", out)
    return r, out.read_text(encoding="utf-8") if out.exists() else ""


def _closed_spans(data: bytes) -> list[tuple[int, int, str]]:
    """Ground truth made without the tool: the boot area and every partition outside OPEN (plus the trailer)."""
    lay = layout.scan(data)
    spans = [(0, lay.prefix, "boot-area")]
    spans += [(e.address, e.address + e.length, f"{e.ident:04x}") for e in lay.entries if e.ident not in OPEN]
    spans.append((lay.trailer_at, len(data), "trailer"))
    return spans


# -- what is read ------------------------------------------------------------------------------------------------


def test_general_region_is_scanned_and_protected_and_unknown_text_never_appears(tmp_path):
    p = _write(tmp_path)
    r, text = _dump(tmp_path, p, "--family", FAMILY)
    assert r.exit_code == 0, r.output
    assert "GENERAL-PARTITION-TEXT" in text
    for needle in [b"HDCP-KEY-LOOKALIKE-817", b"PERIPHERAL-010F-PAYLOAD", b"UNKNOWN-C002-PAYLOAD", b"SECURE-827-LOOKALIKE", b"SECRET-PM-CODE", b"SECURE-R2-MARK"]:
        assert needle.decode() not in text
        assert needle.decode() not in r.output


def test_skipped_regions_are_listed_by_name_offset_and_length_only(tmp_path):
    p = _write(tmp_path)
    r = _run(p, "--family", FAMILY, "--list-regions", "--json")
    doc = json.loads(r.stdout)
    sk = {s["region"]: s for s in doc["data"]["skipped"]}
    assert {"boot-area", "0109", "0817", "0827", "010f", "c002", "d000", "0810", "0820"} <= set(sk)
    assert all(set(s) == {"region", "start", "length", "reason"} for s in sk.values())
    assert "not a listed image" in sk["010f"]["reason"]  # a released record is not enough: the image must be listed by sha256
    assert sk["0817"]["reason"].startswith("partition-id rule")
    assert "unknown" in sk["c002"]["reason"]
    allowed = {a["region"] for a in doc["data"]["allowed"]}
    assert allowed == {"app", "0110", "0111", "0120"}


def test_the_plan_is_built_before_any_payload_byte_is_read_and_only_allowed_spans_reach_the_scanner(tmp_path, monkeypatch):
    p = _write(tmp_path)
    seen = []
    real = rs.read_spans
    monkeypatch.setattr(rs, "read_spans", lambda path, spans: (seen.append([(s.name, s.start, s.end) for s in spans]), real(path, spans))[1])
    r, _ = _dump(tmp_path, p, "--family", FAMILY)
    assert r.exit_code == 0
    assert len(seen) == 1 and {n for n, _, _ in seen[0]} == {"app", "0110", "0111", "0120"}


def test_file_layer_spy_no_protected_or_unknown_byte_is_read(tmp_path):
    data = _image()
    p = _write(tmp_path, data=data)
    closed = _closed_spans(data)
    spy = _Spy(p)
    out = tmp_path / "o.txt"
    with spy.active():
        r = _run(p, "--family", FAMILY, "--enc", "ascii,utf8,utf16le", "-o", out)
    assert r.exit_code == 0 and spy.reads and "GENERAL-PARTITION-TEXT" in out.read_text()
    probes = {(at, len(containers.TABLE_MAGIC)) for at in cl.table_candidates()}  # classify's declared 8-byte magic probes (verdict only)
    for off, n in spy.reads:
        hit = [name for a, b, name in closed if off < b and a < off + n]
        assert not hit or (off, n) in probes, f"read of {n} bytes at {off:#x} touches {hit}"
    assert sum(n for _, n in spy.reads) < len(data)  # never the whole file


def test_output_is_independent_of_every_closed_span(tmp_path):
    data = _image()
    base = _dump(tmp_path, _write(tmp_path, "a.bin", data), "--family", FAMILY, "--enc", "ascii,utf16le", name="a.txt")[1]
    probes = {at for at in cl.table_candidates()}
    for k, (a, b, name) in enumerate(_closed_spans(data)):
        buf = bytearray(data)
        for i in range(a + 1, b - 1):
            if not any(at - 8 < i < at + 8 for at in probes):
                buf[i] = (buf[i] + 1) & 0xFF
        got = _dump(tmp_path, _write(tmp_path, f"m{k}.bin", bytes(buf)), "--family", FAMILY, "--enc", "ascii,utf16le", name=f"m{k}.txt")[1]
        assert got == base, f"output changed when only closed span {name} changed"


def test_010f_records_are_general_and_the_release_is_per_listed_image():
    reg = {r.id: r for r in cl.classify_image(cl.TableRead(0, None, ()), "x")[1]}
    assert "whole-image" in reg
    d = protected.load(FAMILY)
    pc = d.partition_class(0x10F)
    assert pc is not None and pc.state == "general" and pc.readable()
    assert not inputchip.is_released("0" * 64) and not inputchip.is_released(None) and inputchip.closed_spans("0" * 64) == []


def test_pm_key_window_and_boot_area_are_never_spans(tmp_path):
    data = _image()
    p = _write(tmp_path, data=data)
    plan = rs.build_plan(p, family=FAMILY)
    lay = layout.scan(data)
    assert all(s.start >= lay.prefix + containers.PREFIX_LENGTH for s in plan.allowed)


# -- unclassified images -----------------------------------------------------------------------------------------


def test_an_unlisted_image_is_explored_without_its_boot_area(tmp_path):
    data = _image()
    p = _write(tmp_path, data=data)
    lay = layout.scan(data)
    spy = _Spy(p)
    out = tmp_path / "o.txt"
    with spy.active():
        r = _run(p, "-o", out)
    assert r.exit_code == 0 and "GENERAL-PARTITION-TEXT" in out.read_text() and "read for exploration" in r.output
    probes = {(at, 8) for at in cl.table_candidates()}
    closed = [(e.address, e.address + e.length) for e in lay.entries if e.ident in protected.hdcp_partition_ids()]
    for off, n in spy.reads:
        assert off >= lay.prefix or (off, n) in probes, f"read {n} bytes at {off:#x} in the boot area"
        assert all(off + n <= lo or off >= hi for lo, hi in closed), f"read {n} bytes at {off:#x} inside a closed partition"


def test_allow_unclassified_is_still_accepted(tmp_path):
    p = _write(tmp_path)
    assert _run(p, "--allow-unclassified", "-o", tmp_path / "o.txt").exit_code == 0
    assert rs.build_plan(p, allow_unclassified=True).allowed == rs.build_plan(p).allowed


def test_a_raw_image_without_a_table_scans_nothing_even_with_every_flag(tmp_path):
    raw = tmp_path / "raw.bin"
    raw.write_bytes(b"\x00" * 64 + b"LOOKS-LIKE-A-STRING-IN-RAW-8051\0" + b"\xff" * 400)
    for flags in (["--allow-unclassified"], ["--family", FAMILY]):
        r = _run(raw, *flags, "-o", tmp_path / ("o_" + flags[0].strip("-") + ".txt"), "--json")
        doc = json.loads(r.stdout)
        assert doc["data"]["strings"] == 0 and doc["data"]["regions_read"] == []
        assert any(f["code"] == "nothing-scanned" for f in doc["findings"])
    assert _run(raw, "-o", tmp_path / "x.txt").exit_code == 3


def test_unknown_family_name_is_refused(tmp_path):
    assert _run(_write(tmp_path), "--family", "nope", "-o", tmp_path / "o.txt").exit_code == 3


# -- extraction ---------------------------------------------------------------------------------------------------


def test_encodings_min_dedup_and_grep(tmp_path):
    blob = b"alpha-string\0" + b"alpha-string\0" + "café-menu".encode() + b"\0" + "Hello".encode("utf-16-le") + b"\0\0" + b"ab\0"
    p = _write(tmp_path, data=_image(blob))
    _, ascii_text = _dump(tmp_path, p, "--family", FAMILY, "--region", "0120", name="a.txt")
    assert "x2  alpha-string" in ascii_text and "menu" not in ascii_text and "Hello" not in ascii_text and "ab\n" not in ascii_text
    _, u8 = _dump(tmp_path, p, "--family", FAMILY, "--region", "0120", "--enc", "utf8", name="u8.txt")
    assert "café-menu" in u8 and "alpha" not in u8
    _, u16 = _dump(tmp_path, p, "--family", FAMILY, "--region", "0120", "--enc", "utf16le", "--min", "5", name="u16.txt")
    assert "Hello" in u16
    _, nodedup = _dump(tmp_path, p, "--family", FAMILY, "--region", "0120", "--no-dedup", name="nd.txt")
    assert nodedup.count("alpha-string") == 2
    _, g = _dump(tmp_path, p, "--family", FAMILY, "--region", "0120", "--grep", "^alpha", name="g.txt")
    assert "alpha-string" in g and "GENERAL" not in g
    assert _run(p, "--family", FAMILY, "--grep", "(", "-o", tmp_path / "bad.txt").exit_code == 2


def test_tsv_and_json_carry_offsets_and_region_names(tmp_path):
    p = _write(tmp_path)
    _, tsv = _dump(tmp_path, p, "--family", FAMILY, "--region", "0120", fmt="tsv", name="a.tsv")
    lines = tsv.splitlines()
    assert lines[0] == "region\toffset\tenc\tcount\ttext"
    row = next(x for x in lines if "GENERAL-PARTITION-TEXT" in x).split("\t")
    assert row[0] == "0120" and row[1] == "0x0" and row[2] == "ascii" and row[3] == "1"
    _, js = _dump(tmp_path, p, "--family", FAMILY, "--region", "0120", fmt="json", name="a.json")
    doc = json.loads(js)
    assert doc["schema"] == rs.SCHEMA and doc["regions_read"] == ["0120"] and doc["skipped"]
    s = next(x for x in doc["strings"] if x["text"] == "GENERAL-PARTITION-TEXT")
    assert s["region"] == "0120" and s["offset"] == 0 and s["offsets"] == [{"region": "0120", "offset": 0}]


def test_partition_alias_and_the_inflated_application_and_compressed_partition(tmp_path):
    p = _write(tmp_path)
    plan = rs.build_plan(p, family=FAMILY, regions=["0111"])
    assert [s.name for s in plan.allowed] == ["0111"]
    hits = rs.scan_path(p, rs.build_plan(p, family=FAMILY, regions=["app"]), ("ascii",), 4)
    assert hits and {h.region for h in hits} == {"app"}  # inflated: the synthetic application is words, not a DEFLATE stream
    r = _run(p, "--family", FAMILY, "--partition", "0120", "--list-regions", "--json")
    assert [a["region"] for a in json.loads(r.stdout)["data"]["allowed"]] == ["0120"]


# -- output guard -------------------------------------------------------------------------------------------------


def _repo_root() -> Path:
    root = lib.find_repo()
    if subprocess.run(["git", "ls-files", "--error-unmatch", "README.md"], cwd=root, capture_output=True).returncode:
        pytest.skip("not a git work tree with README.md tracked")
    return root


def test_output_refuses_tracked_non_ignored_and_existing_paths(tmp_path):
    p = _write(tmp_path)
    root = _repo_root()
    tracked = next(Path(x) for x in subprocess.run(["git", "ls-files", "README.md"], cwd=root, capture_output=True, text=True).stdout.split())
    cases = [root / tracked, root / "mstarfw" / "tests" / "rawstrings_must_not_exist.txt"]
    before = (root / tracked).read_bytes()
    for c in cases:
        r = _run(p, "--family", FAMILY, "-o", c)
        assert r.exit_code == 3 and ("tracked" in r.output or "not ignored" in r.output or "exists" in r.output), r.output
    assert not cases[1].exists() and (root / tracked).read_bytes() == before
    out = tmp_path / "keep.txt"
    out.write_text("keep")
    assert _run(p, "--family", FAMILY, "-o", out).exit_code == 3 and out.read_text() == "keep"
    with pytest.raises(RefusedError):
        cmd.refuse_unsafe_target(root / "mstarfw" / "tests" / "rawstrings_must_not_exist.txt")


def test_default_output_goes_to_the_ignored_strings_folder_and_is_never_overwritten(tmp_path):
    p = _write(tmp_path)
    r = _run(p, "--family", FAMILY, "--repo", tmp_path / "repo")
    assert r.exit_code == 0, r.output
    f = tmp_path / "repo" / ".mstarfw" / "strings" / "s.txt"
    assert f.is_file() and "GENERAL-PARTITION-TEXT" in f.read_text()
    again = _run(p, "--family", FAMILY, "--repo", tmp_path / "repo")
    assert again.exit_code == 3 and "never overwrites" in again.output
    r = _run(p, "--family", FAMILY, "-o", "-")
    assert r.exit_code == 0 and "GENERAL-PARTITION-TEXT" in r.output


def test_the_repository_ignores_the_default_folder():
    root = _repo_root()
    assert subprocess.run(["git", "check-ignore", "-q", ".mstarfw/strings/x.txt"], cwd=root).returncode == 0


# -- diff, versions, records ---------------------------------------------------------------------------------------


def test_diff_shows_strings_present_in_one_image_and_never_a_protected_one(tmp_path):
    a = _write(tmp_path, "a.bin", _image(b"COMMON-TEXT\0ONLY-IN-A\0"))
    b = _write(tmp_path, "b.bin", _image(b"COMMON-TEXT\0ONLY-IN-B\0", {0x817: b"HDCP-ONLY-IN-B-817\0"}))
    r = _run("diff", a, b, "--family", FAMILY, "--as", "json", "-o", tmp_path / "d.json", "--json")
    assert r.exit_code == 0, r.output
    doc = json.loads((tmp_path / "d.json").read_text())
    assert [x["text"] for x in doc["strings"] if x["side"] == "only_in_a"] == ["ONLY-IN-A"]
    assert [x["text"] for x in doc["strings"] if x["side"] == "only_in_b"] == ["ONLY-IN-B"]
    assert doc["common"] >= 1 and "HDCP-ONLY-IN-B" not in json.dumps(doc)
    assert _run("diff", a, "--family", FAMILY).exit_code == 2


def _library(tmp: Path, versions: dict[str, bytes]) -> Path:
    repo = tmp / "repo"
    (repo / lib.LIB_DIR).mkdir(parents=True)
    recs = []
    for i, (ver, data) in enumerate(versions.items()):
        f = repo / lib.LIB_DIR / f"img_{ver}.bin"
        f.write_bytes(data)
        recs.append({"sha256": f"{i:02x}" * 32, "kind": "firmware-image", "version": ver, "model": "TESTMON", "name": f.name, "locations": [{"path": f"{lib.LIB_DIR}/{f.name}"}]})
    (repo / lib.LIB_DIR / lib.CATALOG_NAME).write_text(json.dumps({"schema": lib.SCHEMA, "images": recs, "excluded": []}))
    return repo


def test_versions_walk_gives_first_and_last_version_and_resolves_a_sha_prefix(tmp_path):
    repo = _library(tmp_path, {"1.0": _image(b"OLD-ONLY\0ALWAYS\0"), "2.0": _image(b"ALWAYS\0NEW-FROM-2\0"), "10.0": _image(b"ALWAYS\0NEW-FROM-2\0LATE-ONE\0")})
    r = _run("diff", "--versions", "testmon", "--family", FAMILY, "--repo", repo, "--as", "tsv", "-o", tmp_path / "v.tsv")
    assert r.exit_code == 0, r.output
    rows = {x.split("\t")[3]: x.split("\t")[:3] for x in (tmp_path / "v.tsv").read_text().splitlines()[1:]}
    assert rows["OLD-ONLY"] == ["1.0", "1.0", "1"] and rows["ALWAYS"] == ["1.0", "10.0", "3"]
    assert rows["NEW-FROM-2"] == ["2.0", "10.0", "2"] and rows["LATE-ONE"] == ["10.0", "10.0", "1"]  # 10.0 sorts after 2.0
    r = _run("0000", "--family", FAMILY, "--repo", repo, "-o", tmp_path / "by_sha.txt")
    assert r.exit_code == 0 and "OLD-ONLY" in (tmp_path / "by_sha.txt").read_text()
    assert _run("ffff", "--repo", repo).exit_code == 3


def test_record_writes_a_committable_cmd_record_with_the_command_input_and_output_hash(tmp_path):
    repo = _library(tmp_path, {"1.0": _image()})
    out, rec = tmp_path / "o.tsv", tmp_path / "o.cmd"
    r = _run("0000", "--family", FAMILY, "--repo", repo, "--region", "app", "--as", "tsv", "--min", "4", "-o", out, "--record", rec)
    assert r.exit_code == 0, r.output
    d = json.loads(rec.read_text())
    import hashlib

    assert d["schema"] == "mstarfw.rawstrings-cmd/1" and d["command"].startswith("mstarfw rawstrings 0000 ") and "--region app" in d["command"]
    assert d["inputs"] == [{"name": "img_1.0.bin", "sha256_16": "00" * 8}]
    assert d["output"]["sha256_16"] == hashlib.sha256(out.read_bytes()).hexdigest()[:16] and d["output"]["lines"] == out.read_text().count("\n")
    assert not re.search(r"[0-9a-f]{33,}", rec.read_text())
    assert _run("0000", "--family", FAMILY, "--repo", repo, "-o", tmp_path / "o2.txt", "--record", rec).exit_code == 3  # never overwritten


def test_json_report_validates_against_the_report_schema(tmp_path):
    from mstarfw.report import schema

    r = _run(_write(tmp_path), "--family", FAMILY, "-o", tmp_path / "o.txt", "--json")
    assert schema.validate(json.loads(r.stdout)) == []


# -- real library images (skipped when absent) ------------------------------------------------------------------------


def _real(family: str | None = None):
    root = _repo_root()
    cat = lib.Catalog.load(root / lib.LIB_DIR / lib.CATALOG_NAME)
    for rec in cat.records.values():
        if rec.get("kind") != "firmware-image":
            continue
        hit = protected.find_image(rec["sha256"])
        path = cmd._record_path(root, rec)
        if path is not None and ((family is None and hit is not None) or (hit is not None and hit[0].family == family)):
            yield path, rec, hit


def test_real_listed_image_scans_only_general_regions_when_present(tmp_path):
    got = next(((p, r, h) for p, r, h in _real() if h[0].family != "dell-xps2720"), None)
    if got is None:
        pytest.skip("needs a listed library firmware image (bring your own firmware: mstarfw library add)")
    path, rec, _ = got
    plan = rs.build_plan(path, sha256=rec["sha256"])
    assert plan.basis != "unclassified" and plan.allowed
    ids = {int(s.name, 16) for s in plan.allowed if re.fullmatch(r"[0-9a-f]{4}", s.name)}
    assert not ids & rs.NEVER_IDS and 0x10F not in ids
    r = _run(rec["sha256"][:12], "--list-regions", "--json")
    assert r.exit_code == 0, r.output


def test_real_xps_2720_raw_image_scans_nothing_when_present(tmp_path):
    got = next(_real("dell-xps2720"), None)
    if got is None:
        pytest.skip("needs the Dell XPS One 2720 raw image in the library")
    path, rec, _ = got
    r = _run(rec["sha256"][:12], "--json", "-o", tmp_path / "x.txt")
    doc = json.loads(r.stdout)
    assert doc["data"]["regions_read"] == [] and doc["data"]["strings"] == 0
    assert _run(rec["sha256"][:12], "--allow-unclassified", "--json", "-o", tmp_path / "y.txt").exit_code in (0, 1)


def test_another_familys_releases_open_nothing_in_an_unlisted_image(tmp_path):
    """`--family` lends the records of a listed product line. Its releases say nothing about a file nobody has looked at."""
    from mstarfw import synthetic
    from mstarfw.image import rawstrings

    p = tmp_path / "x.bin"
    p.write_bytes(synthetic.build_image(raw_partitions={0x816: b"\x11" * 400, 0x826: b"\x22" * 400}))
    for family in ("samsung-odyssey-g5", "ktc-m27p20p", "lg-28mq780"):
        plan = rawstrings.build_plan(p, family=family)
        assert plan.allowed and not {"0109", "0816", "0817", "0826", "0827"} & {s.name for s in plan.allowed}, family

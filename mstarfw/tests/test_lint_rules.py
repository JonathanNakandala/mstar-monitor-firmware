"""The lint rule registry, the extra rules (each with a passing and a failing fixture), selection and exit codes."""

import json
import struct

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs.resources import StringContainer
from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.image import layout, lint, rules
from mstarfw.report import validate

runner = CliRunner()


def of(data, rule, **kw):
    rep, _ = rules.run(data, select=rule, **kw)
    return [f for f in rep.findings if f.code == rule or f.code.startswith(rule)]


def set_entry(data: bytes, which: int, **fields) -> bytes:
    """Rewrite one partition table entry (address / length / flags / ident) without fixing anything else."""
    lay = layout.scan(data)
    b = bytearray(data)
    for i, e in enumerate(lay.entries):
        if e.ident == which:
            vals = {"ident": e.ident, "address": e.address, "length": e.length, "flags": e.flags, **fields}
            struct.pack_into(">HIIB", b, lay.table_at + 14 + 11 * i, vals["ident"], vals["address"], vals["length"], vals["flags"])
            return bytes(b)
    raise KeyError(which)


def entry(data, ident):
    return next(e for e in layout.scan(data).entries if e.ident == ident)


# ---- registry -----------------------------------------------------------------------------------------------

def test_registry_is_complete_and_documented():
    ids = list(rules.REGISTRY)
    assert len(ids) == len(set(ids)) and len(ids) >= 20
    for r in rules.REGISTRY.values():
        assert r.rationale and r.evidence in ("[C]", "[I]", "[U]") and r.severity in ("info", "warn", "fail")
    assert {"stale-checksum", "partition-size", "region-overlap", "string-glyphs", "index-overlap"} <= set(ids)
    assert set(rules.DEFAULT_IDS).isdisjoint({"stale-checksum", "partition-size", "region-overlap", "string-glyphs"})


def test_every_default_finding_code_maps_to_a_registered_default_rule(synth):
    rep = lint.lint(synth)
    assert {rules.rule_of(f.code) for f in rep.findings} <= set(rules.DEFAULT_IDS)
    for code in ("part-0820", "part-0820-bounds", "part-packing", "against-0109", "boot-range", "update-package"):
        assert rules.rule_of(code) in rules.REGISTRY


def test_default_run_equals_plain_lint(synth, synth_patched):
    for data in (synth, synth_patched):
        plain = lint.lint(data)
        rep, ran = rules.run(data)
        assert [f.as_dict() for f in rep.findings] == [f.as_dict() for f in plain.findings] and rep.exit_code == plain.exit_code
        assert [r.id for r in ran] == rules.DEFAULT_IDS
    rep, _ = rules.run(synth_patched, synth)
    assert [f.as_dict() for f in rep.findings] == [f.as_dict() for f in lint.lint(synth_patched, synth).findings]


def test_select_ignore_and_groups(synth):
    assert [r.id for r in rules.resolve("boot-crc32,sum16")] == ["sum16", "boot-crc32"]
    assert "sum16" not in [r.id for r in rules.resolve(None, "sum16")]
    assert [r.id for r in rules.resolve("default", "default")] == []
    assert {r.id for r in rules.resolve("extra")} == {"stale-checksum", "partition-size", "region-overlap", "string-glyphs"}
    assert rules.resolve(None, None, True)[-1].id == "index-blank" and "index-format" not in [r.id for r in rules.resolve()]
    assert [r.id for r in rules.resolve(["sum16", "image-size"], "image-size")] == ["sum16"]
    with pytest.raises(MstarfwError):
        rules.resolve("no-such-rule")
    rep, _ = rules.run(synth, select="sum16")
    assert {f.code for f in rep.findings} == {"sum16"} and rep.exit_code == 0


def test_exit_code_ladder_follows_the_selected_rules(synth):
    img = containers.parse_image(synth)
    b = bytearray(synth)
    b[img.trailer_at] ^= 0xFF  # stale trailer CRC: a warning
    b[img.prefix + 0x100] ^= 1  # and a stale boot CRC: a failure
    data = bytes(b)
    assert rules.run(data)[0].exit_code == 2
    assert rules.run(data, ignore="boot-crc32,app-inflate")[0].exit_code == 1
    assert rules.run(data, select="sum16")[0].exit_code == 0


# ---- stale-checksum -----------------------------------------------------------------------------------------

def test_stale_checksum_passes_on_a_clean_image(synth):
    assert of(synth, "stale-checksum") == []


def test_stale_checksum_fails_on_each_field(synth):
    img = containers.parse_image(synth)
    p = img.partitions[0x810]
    b = bytearray(synth)
    b[p.entry.address + p.entry.length - 1] ^= 0xFF
    b[img.trailer_at] ^= 0xFF
    b[img.prefix + 0x100] ^= 1
    got = {(f.level, f.message.split(" of ")[0]) for f in of(bytes(b), "stale-checksum")}
    assert got == {("fail", "partition-crc16"), ("warn", "trailer-crc32"), ("fail", "boot-crc32")}
    assert any("fixcrc" in f.message for f in of(bytes(b), "stale-checksum"))


def test_stale_checksum_is_quiet_on_an_unusable_image():
    assert of(b"\0" * 4096, "stale-checksum") == []


# ---- partition-size -----------------------------------------------------------------------------------------

def test_partition_size_passes_on_a_clean_image(synth, synth_patched):
    assert of(synth, "partition-size") == [] and of(synth_patched, "partition-size") == []


def test_partition_size_fails_on_odd_empty_and_unpadded(synth):
    e = entry(synth, 0x810)
    unpadded = of(set_entry(synth, 0x810, length=e.length - 1), "partition-size")
    assert len(unpadded) == 1 and "multiple of 8" in unpadded[0].message and unpadded[0].level == "warn"
    raw = synthetic.build_image(raw_partitions={0x900: b"abc"})
    assert "odd length" in of(raw, "partition-size")[0].message
    assert "empty" in of(set_entry(synth, 0x810, length=0), "partition-size")[0].message


# ---- region-overlap -----------------------------------------------------------------------------------------

def test_region_overlap_passes_on_a_clean_image(synth):
    assert of(synth, "region-overlap") == []


def test_region_overlap_fails_on_overlap_duplicate_and_app_collision(synth):
    e = entry(synth, 0x810)
    over = of(set_entry(synth, 0x810, address=e.address - 8), "region-overlap")
    assert over and all(f.level == "fail" for f in over) and any("overlaps" in f.message for f in over)
    dup = of(set_entry(synth, 0x810, ident=0x820), "region-overlap")
    assert any("appears 2 times" in f.message for f in dup)
    first = sorted(layout.scan(synth).entries, key=lambda x: x.address)[0]
    inside_app = set_entry(synth, first.ident, address=layout.scan(synth).desc[3] - 16)
    assert any("inside the application" in f.message for f in of(inside_app, "region-overlap"))
    last = sorted(layout.scan(synth).entries, key=lambda x: x.address)[-1]
    assert any("past the trailer" in f.message for f in of(set_entry(synth, last.ident, length=last.length + 4), "region-overlap"))


# ---- string-glyphs ------------------------------------------------------------------------------------------

def strings_image(text: str) -> bytes:
    cont = StringContainer(b"MST\0" + bytes(60), struct.pack(">3I", 0, 0, 0), 0, [[(text + "\0").encode("utf-16le")] * 3] * 2).serialise()
    return synthetic.build_image({0x110: synthetic.make_font(6), 0x820: cont})


def test_string_glyphs_passes_when_every_character_has_a_glyph():
    assert of(strings_image("ABCDEF"), "string-glyphs") == []


def test_string_glyphs_fails_on_a_character_no_font_has():
    got = of(strings_image("ABC 会"), "string-glyphs")
    assert len(got) == 2 and all(f.level == "warn" and "U+4F1A" in f.message for f in got)  # one finding per language column


def test_string_glyphs_skips_images_without_strings_or_fonts(synth):
    assert of(synthetic.build_dough_like(), "string-glyphs") == []
    assert of(synthetic.build_image({0x820: synthetic.make_strings()}), "string-glyphs") == []  # no font partition


# ---- index rules --------------------------------------------------------------------------------------------

HEAD = "address\tsize\tname\tsubsystem\n"


def index_file(tmp_path, rows):
    p = tmp_path / "index.tsv"
    p.write_text(HEAD + "".join("\t".join(map(str, r)) + "\n" for r in rows))
    return str(p)


GOOD = [("0x00200010", 16, "alpha", "x"), ("0x00200030", 32, "beta", "x"), ("0x00200060", 8, "FUN_00200060", "x")]


def test_index_rules_pass_on_a_consistent_index(synth, tmp_path):
    app_bytes = containers.parse_image(synth).app_content
    assert any(app_bytes[0x10:0x18]) and any(app_bytes[0x30:0x50])  # the synthetic application has no blank rows there
    rep, ran = rules.run(synth, index=index_file(tmp_path, GOOD))
    assert {r.id for r in ran} >= {"index-format", "index-blank"}
    assert [f for f in rep.findings if f.code.startswith("index")] == [] and rep.exit_code <= 1


@pytest.mark.parametrize("rule,rows", [
    ("index-format", [("0x200010", 16, "alpha", "x")]),
    ("index-format", [("0x00200010", 0, "alpha", "x")]),
    ("index-format", [("0x00200010", 16, "9bad name", "x")]),
    ("index-range", [("0x001ffff0", 16, "low", "x")]),
    ("index-range", [("0x0020ff00", 4096, "high", "x")]),
    ("index-duplicate", [("0x00200010", 16, "a", "x"), ("0x00200010", 8, "b", "x")]),
    ("index-overlap", [("0x00200010", 64, "a", "x"), ("0x00200030", 8, "b", "x")]),
    ("index-name", [("0x00200010", 16, "FUN_00200020", "x")]),
    ("index-name", [("0x00200010", 16, "same", "x"), ("0x00200030", 16, "same", "x")]),
])
def test_index_rules_fail(synth, tmp_path, rule, rows):
    rep, _ = rules.run(synth, select=rule, index=index_file(tmp_path, rows))
    got = [f for f in rep.findings if f.code == rule]
    assert got, rep.findings


def test_accepted_overlap_is_info_not_failure(synth, tmp_path):
    over = [("0x00200010", 64, "a", "x"), ("0x00200030", 8, "b", "x")]
    rep, _ = rules.run(synth, select="index-overlap", index=index_file(tmp_path, over), index_accepted=frozenset({0x200010}))
    got = [f for f in rep.findings if f.code == "index-overlap"]
    assert got and got[0].level == "info" and "accepted" in got[0].message and rep.exit_code == 0


def test_index_blank_flags_zero_rows(tmp_path):
    from mstarfw.image.rules import index as ix

    rows = [{"address": "0x00200000", "size": "8", "name": "z", "_line": 2}, {"address": "0x00200010", "size": "4", "name": "y", "_line": 3}]
    app = bytes(8) + b"\x01" * 8 + b"\xff" * 4 + bytes(4)
    out = ix.analyse(rows, app, None)
    assert [(r, m.split(":")[0]) for r, _s, m in out] == [("index-blank", "line 2"), ("index-blank", "line 3")]
    assert ix.analyse(rows[:1], bytes(range(1, 20)), None) == []


def test_index_rows_are_capped(synth, tmp_path):
    rows = [(f"0x{0x200000 + 0x1000000 + 16 * i:08x}", 16, f"f{i}", "x") for i in range(100)]
    rep, _ = rules.run(synth, select="index-range", index=index_file(tmp_path, rows))
    got = [f for f in rep.findings if f.code == "index-range"]
    assert len(got) == 41 and "60 more" in got[-1].message


def test_missing_or_headerless_index_is_an_input_error(synth, tmp_path):
    with pytest.raises(MstarfwError):
        rules.run(synth, index=str(tmp_path / "nope.tsv"))
    bad = tmp_path / "bad.tsv"
    bad.write_text("a\tb\n1\t2\n")
    with pytest.raises(MstarfwError):
        rules.run(synth, index=str(bad))


# ---- the command --------------------------------------------------------------------------------------------

def test_check_default_output_unchanged_and_select_applies(synth_file):
    base = runner.invoke(app, ["check", str(synth_file)])
    again = runner.invoke(app, ["check", str(synth_file), "--select", "default"])
    assert base.stdout == again.stdout and base.exit_code == again.exit_code
    only = runner.invoke(app, ["check", str(synth_file), "--select", "sum16"])
    assert only.exit_code == 0 and "boot-crc32" not in only.stdout and "sum16" in only.stdout
    ign = runner.invoke(app, ["check", str(synth_file), "--ignore", "sum16,image-size"])
    assert "sum16" not in ign.stdout and "boot-crc32" in ign.stdout


def test_check_extra_rules_through_the_cli(synth_file):
    data = bytearray(synth_file.read_bytes())
    img = containers.parse_image(bytes(data))
    data[img.trailer_at] ^= 0xFF
    synth_file.write_bytes(bytes(data))
    r = runner.invoke(app, ["check", str(synth_file), "--select", "stale-checksum"])
    assert r.exit_code == 1 and "stale-checksum" in r.stdout and "trailer-crc32 of trailer" in r.stdout
    r = runner.invoke(app, ["check", str(synth_file), "--select", "stale-checksum", "--ignore", "extra"])
    assert r.exit_code == 0


def test_check_unknown_rule_and_missing_path_are_usage_or_input_errors(synth_file):
    r = runner.invoke(app, ["check", str(synth_file), "--select", "bogus"])
    assert r.exit_code == 3 and "unknown rule" in r.stderr
    assert runner.invoke(app, ["check"]).exit_code == 2
    assert runner.invoke(app, ["check", str(synth_file), "--index", str(synth_file.parent / "none.tsv")]).exit_code == 3


def test_check_list_rules_text_and_json():
    r = runner.invoke(app, ["check", "--list-rules"])
    assert r.exit_code == 0 and "stale-checksum" in r.stdout and "boot-crc32" in r.stdout and "index-overlap" in r.stdout
    doc = json.loads(runner.invoke(app, ["check", "--list-rules", "--json"]).stdout)
    assert validate(doc) == [] and [x["id"] for x in doc["data"]["rules"]] == list(rules.REGISTRY)
    assert set(doc["data"]["groups"]) == {"all", "default", "extra", "index"}


def test_check_json_carries_rule_ids_and_validates(synth_file, tmp_path):
    idx = index_file(tmp_path, [("0x00200010", 64, "a", "x"), ("0x00200030", 8, "b", "x")])
    r = runner.invoke(app, ["check", str(synth_file), "--index", idx, "--json"])
    doc = json.loads(r.stdout)
    assert validate(doc) == [] and r.exit_code == doc["exit_code"] == 2
    assert all("rule" in f for f in doc["data"]["findings"])
    assert any(f["rule"] == "index-overlap" for f in doc["data"]["findings"]) and "index-overlap" in doc["data"]["rules"]
    assert "stale-checksum" not in doc["data"]["rules"]

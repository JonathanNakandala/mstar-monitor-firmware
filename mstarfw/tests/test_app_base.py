"""Where the application lies is read from the file. Two made-up images hold the same program, one loaded at 0x200000 as on nearly
every monitor, one at 0x180000 as on the Dell S718QL: every command finds the same things and gives each file's own addresses."""

import json

import pytest
from typer.testing import CliRunner

import test_fald
import test_menutext
import test_tables
from mstarfw import synthetic
from mstarfw.build import rebase
from mstarfw.cli import app
from mstarfw.commands import app_strings, bisect, diffreport, fontdiscover
from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError, RefusedError
from mstarfw.formats import cjkdiscover, langpack, menutext, osdsource
from mstarfw.formats import tables as T
from mstarfw.image import anatomy, anchor, boardfacts, boardsafe, codescan, impact, patchfile, patchrun, report_sections, report_share, search
from mstarfw.image import bisect as search_edits
from mstarfw.image import transfer_names as tn
from mstarfw.image.compare import load_inputs
from mstarfw.image.model import FirmwareImage
from mstarfw.image.report_source import Source
from mstarfw.image.rules import index as index_rule
from mstarfw.matrix import report as matrix
from mstarfw.matrix import vendor
from mstarfw.picture import loader

runner = CliRunner()
LOADS = {"usual": 0x200000, "low": 0x180000}
BASES = {k: v + 0x3800 for k, v in LOADS.items()}
TEXT = b"Zebra-Marker-One"


def program(base: int) -> tuple[bytes, dict[str, int]]:
    """The usual made-up program, then a text, a zone configuration, one menu language table and a table of vendor messages."""
    data, at = bytearray(synthetic._compressible(6000, 9)), {}
    for name, make in (("text", lambda _: b"\0" + TEXT + b"\0"), ("zones", lambda _: test_fald.struct_for("A")),
                       ("menu", lambda here: test_menutext._app(base=here)[0]),
                       ("vendor", lambda _: test_menutext._table(set(vendor.MSTAR_VENDOR_SLOTS), 208, base + 0x200, base) + bytes(64))):
        data += bytes(-len(data) % 16)
        at[name] = len(data)
        data += make(base + len(data))
    at["text"] += 1
    return bytes(data), at


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    out = {}
    for name, load in LOADS.items():
        content, at = program(BASES[name])
        data = synthetic.build_image({0x810: synthetic.make_bitmaps()}, app=content, load=load)
        path = tmp_path_factory.mktemp("base") / f"{name}.bin"
        path.write_bytes(data)
        out[name] = (path, data, content, at)
    return out


@pytest.fixture(params=LOADS)
def image(request, made):
    return (*made[request.param], BASES[request.param])


def doc(*args, codes=(0, 1)):
    r = runner.invoke(app, [*map(str, args), "--json"])
    assert r.exit_code in codes, r.output
    return json.loads(r.stdout)["data"]


def test_the_address_comes_from_the_descriptor(made):
    for name, (_, data, _, _) in made.items():
        img = FirmwareImage.parse(data)
        assert codescan.header_base(img) == containers.app_base(img.desc) == containers.stated_app_base(img.desc) == BASES[name]
    for useless in (None, (), (1,), (1, 0), (1, 0xFFFFFFF0), (1, 0x200001)):
        assert containers.stated_app_base(useless) is None and containers.app_base(useless) == 0x203800


def test_menu_text(image, tmp_path, monkeypatch):
    path, data, content, _, base = image
    assert len(doc("app-strings", "menu", path)["tables"]) == 1
    assert anatomy.app_text(content, base)["language_tables"] == 1
    (triaged,) = doc("triage", path)["images"]
    assert triaged["text"]["language_tables"] == 1
    src = osdsource.load_source(path)
    assert src.kind == "prop" and src.base == base
    monkeypatch.setattr(cjkdiscover, "bitmap_key", lambda font, glyph: b"")  # the made-up text names a glyph the store lacks
    assert len(cjkdiscover._Store("x", content, base).decoded["tables"]) == 1
    out = tmp_path / "menu.json"
    assert runner.invoke(app, ["app-strings", "menu-export", str(path), "--out", str(out)]).exit_code == 0
    new = tmp_path / "app.bin"
    r = runner.invoke(app, ["app-strings", "menu-import", str(path), str(out), "--out", str(new), "--column", "0"])
    assert r.exit_code == 0 and new.read_bytes() == content
    assert runner.invoke(app, ["app-strings", "menu-glyphs", str(path), "--table", "0"]).exit_code == 0
    source = Source(path)
    safe = report_share.Safe()
    report_share._menu(source, safe)
    assert safe.values["text_tables"] == 1 and report_sections.menu(source)
    facts = boardfacts._languages(boardsafe.read(path), content)
    assert facts["menu_languages"]["value"]


def test_menu_import_needs_the_files_own_address(made):
    _, _, content, _ = made["low"]
    with pytest.raises(MstarfwError, match="no entries"):
        app_strings.plan_menu_import(content, app_strings.sf.Catalog(["en"]), 0, "en")


def test_where(image, made):
    path, _, _, at, base = image
    (hit,) = doc("where", "Zebra-Marker", path)["images"][0]["hits"]
    assert (hit["offset"], hit["runtime"], hit["label"]) == (at["text"], base + at["text"], base + at["text"] - 0x3800)
    for mode, address in (("runtime", hit["runtime"]), ("label", hit["label"]), ("app", hit["offset"])):
        loc = doc("where", hex(address), path, "--addr", mode)["images"][0]["location"]
        assert (loc["offset"], loc["runtime"], loc["label"]) == (hit["offset"], hit["runtime"], hit["label"])
    region = search.regions(FirmwareImage.read(path))[0]
    assert search.menu_hits(region, search.parse_query("glyph:0x0c,0x0d"))


def test_where_gives_each_of_two_files_its_own_address(made):
    images = doc("where", "Zebra-Marker", *(made[n][0] for n in LOADS))["images"]
    assert [i["hits"][0]["runtime"] for i in images] == [b + made["usual"][3]["text"] for b in BASES.values()]


@pytest.mark.parametrize("name", LOADS)
def test_picture_tables(name, tmp_path):
    path, base = tmp_path / "pictures.bin", BASES[name]
    path.write_bytes(synthetic.build_image({}, app=bytes(test_tables.build_app()[0]), load=LOADS[name]))
    rows = doc("tables", "list", path)["tables"]
    assert rows and all(r["run_time_address"] == r["offset"] + base for r in rows)
    assert all(r["run_time_address"] == r["offset"] + 16 for r in doc("tables", "list", path, "--base", 16)["tables"])
    own = loader.from_image(path)["tables"]
    assert own and all(t["source"]["run_time_address"] == t["source"]["application_offset"] + base for t in own)


def test_comparisons_use_the_address_of_each_file(made, monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(T, "find_tables", lambda app, base=0, only=None: seen.append(base) or T.TableSet({}, {}, len(app), base))
    paths = [made[n][0] for n in LOADS]
    doc("tables", "compare", *paths)
    assert seen == [*BASES.values()]
    seen.clear()
    index = tmp_path / "index.tsv"  # labels as the second file has them: it is A here
    index.write_text(f"address\tsize\tname\tsubsystem\n{LOADS['low'] + 0x100:#010x}\t64\tfirst\tosd\n")
    rep = diffreport.build_report(load_inputs(paths[::-1], None, None), paths[::-1], index=index)
    assert seen == [*BASES.values()][::-1] and rep.data["function_index"]["considered"] == 1
    seen.clear()
    res = matrix.build(dict(zip(LOADS, paths)), skip={"identity", "partitions", "runs", "strings"})
    assert seen == [*BASES.values()] and all(m["tables"] == 1 for m in res["menu"].values())
    skip = {"identity", "partitions", "runs", "strings", "pm", "vcp", "menu", "tables", "fonts"}
    functions = matrix.build(dict(zip([*LOADS][::-1], paths[::-1])), index, skip)  # the labels are those of the reference, here the low one
    assert functions["functions"]["per_firmware"]["usual"]["matched"] == 1
    found = res["vcp"]["vendor_tables"]["per_firmware"]
    assert {n: found[n]["mstar"]["table_at"] for n in LOADS} == {n: BASES[n] + made[n][3]["vendor"] for n in LOADS}


def test_font_discovery_uses_the_address_of_each_file(made, monkeypatch):
    seen = {}
    monkeypatch.setattr(langpack, "string_set_of", lambda img: None)
    monkeypatch.setattr(cjkdiscover, "discover_stores", lambda *a: seen.update(a[-1]) or {})
    fontdiscover._discover([made[n][0] for n in LOADS], made["usual"][0], [])
    assert seen == BASES


def test_the_font_map_reads_the_files_own_address(made, monkeypatch):
    seen, real = [], menutext.decode_tables
    monkeypatch.setattr(menutext, "decode_tables", lambda app, base=0: seen.append(base) or real(app, base))
    for n in LOADS:
        fontdiscover._coverage_report(FirmwareImage.parse(made[n][1]), n)
    assert seen == [*BASES.values()]


def test_zone_configuration(image):
    path, _, _, at, base = image
    found = doc("fald", "info", path)
    assert int(found["config"]["struct_ram"], 16) == at["zones"] + base
    assert f"offset + {base:#x})" in runner.invoke(app, ["fald", "info", str(path)]).stdout


def test_an_application_by_itself_says_that_its_address_is_assumed(made, tmp_path):
    path = tmp_path / "application.bin"
    path.write_bytes(bytes(test_tables.build_app()[0]))
    for args in (["tables", "list"], ["app-strings", "menu"]):
        assert containers.BASE_ASSUMED in runner.invoke(app, [*args, str(path)]).stdout
        assert containers.BASE_ASSUMED in runner.invoke(app, [*args, str(path), "--json"]).stdout
        assert containers.BASE_ASSUMED not in runner.invoke(app, [*args, str(made["usual"][0])]).stdout
    args = ["picture", "export", str(path), "--format", "json", "--out-dir"]
    assert containers.BASE_ASSUMED in runner.invoke(app, [*args, str(tmp_path / "p")]).stdout
    assert containers.BASE_ASSUMED not in runner.invoke(app, ["tables", "list", str(path), "--base", "4096"]).stdout


def test_names_keep_the_two_files_apart(monkeypatch):
    src = synthetic._compressible(4000, 5)
    dst = bytes(range(64)) + src
    rows = [{"label": LOADS["low"] + 400, "size": 600, "name": "f", "subsystem": "osd"}]
    got = tn.match_bytes(src, rows, dst, base=LOADS["low"], other_base=LOADS["usual"])
    assert {k: m.other_label for k, m in got.items()} == {LOADS["low"] + 400: LOADS["usual"] + 464}
    same = tn.match_bytes(src, rows, dst, base=LOADS["low"])
    assert {m.other_label for m in same.values()} == {LOADS["low"] + 464}


@pytest.mark.parametrize("core", ["rust", "python"])
def test_shingle_names_keep_the_two_files_apart(core, monkeypatch):
    from test_names_shingle import BASE, build, index_for, make_body

    if core == "python":
        monkeypatch.setattr(tn.matchcore, "native", lambda: None)
    src, offs = build([make_body(i) for i in range(6)])
    rows = index_for([make_body(i) for i in range(6)], offs, [f"f{i}" for i in range(6)])
    plain = tn.match_shingles(src, rows, src)
    moved = [{**r, "label": r["label"] - BASE + LOADS["low"]} for r in rows]
    got = tn.match_shingles(src, moved, src, base=LOADS["low"], other_base=LOADS["usual"])
    assert plain and [(m.label - LOADS["low"], m.other_label, m.other_end) for m in got.values()] == [(m.label - BASE, m.other_label, m.other_end) for m in plain.values()]


def test_the_names_command_reads_both_addresses(made, tmp_path):
    index = tmp_path / "index.tsv"
    index.write_text(f"address\tsize\tname\tsubsystem\n{LOADS['low'] + 0x400:#010x}\t512\tgamma\tpicture\n")
    data = doc("names", "transfer", "--from", made["low"][0], "--to", made["usual"][0], "--index", index, "--min-confidence", "low")
    assert [int(r["target_label"], 16) for r in data["rows"]] == [LOADS["usual"] + 0x400]


def test_index_rule():
    content = bytes(range(1, 200))
    rows = [{"_line": 2, "address": f"{LOADS['low'] + 8:#010x}", "size": "16", "name": "f"}]
    assert index_rule.analyse(rows, content, None, base=LOADS["low"]) == []
    assert [r[0] for r in index_rule.analyse(rows, content, None)] == ["index-range"]


def test_index_rule_reads_the_file(image):
    _, data, content, _, base = image
    assert index_rule._app(data) == (content, base - 0x3800)


# -- changing -----------------------------------------------------------------------------------------------------------------


def patch_text(content: bytes, where: str, offset: int) -> str:
    old = content[offset]
    return (f'name = "p"\nreason = "r"\nevidence = "[C]"\n[applies-to]\nfamily = "?"\n[[edit]]\ntarget = "app"\n{where}\n'
            f'old = "{old:02x}"\nnew = "{old ^ 1:02x}"\n')


def test_impact_and_bisect_give_the_files_own_address(image):
    _, data, content, at, base = image
    pf = patchfile.parse(patch_text(content, f"offset = {at['text']}", at["text"]))
    new = patchrun.run(data, patchfile.replace(pf, family=patchrun.soc_of(FirmwareImage.parse(data)))).out
    (change,) = [c for c in impact.changes(FirmwareImage.parse(data), FirmwareImage.parse(new)) if c.kind == "code"]
    assert change.address == base + at["text"]
    assert impact.judge([change], {"r": [(change.address, 2)]})[0].status == "executed"
    assert bisect.edit_row(pf, 1, base)["address"] == base + at["text"]
    rep = bisect.build_report(search_edits.Result(1, culprit=1, status="found"), pf, "", "", base)
    assert rep.data["culprit"]["address"] == base + at["text"]


def test_impact_refuses_two_different_programs(made):
    a, b = (FirmwareImage.parse(made[n][1]) for n in LOADS)
    with pytest.raises(MstarfwError, match="different addresses"):
        impact.changes(a, b)


def test_a_patch_with_addresses_is_refused_where_the_program_loads_elsewhere(made, tmp_path):
    """The address in a patch file is read as offset + 0x203800. Stricter only: an `offset` works as before."""
    _, usual, content, at = made["usual"]
    path, low, low_content, _ = made["low"]
    fam = patchrun.soc_of(FirmwareImage.parse(low))
    by_address = patchfile.replace(patchfile.parse(patch_text(content, f"address = {0x203800 + at['text']}", at["text"])), family=fam)
    by_offset = patchfile.replace(patchfile.parse(patch_text(content, f"offset = {at['text']}", at["text"])), family=fam)
    assert by_address == by_offset and low_content[at["text"]] == content[at["text"]]  # the old byte alone would not stop it
    assert patchrun.run(usual, by_address).out == patchrun.run(usual, by_offset).out
    assert patchrun.run(low, by_offset).out != low
    for call in (lambda: patchrun.run(low, by_address), lambda: patchrun.run(low, by_address.inverse()), lambda: anchor.rebase(by_address, low),
                 lambda: rebase.rebase_patch(by_address, usual, recipe_sha256="", old_data=low), lambda: rebase.rebase_patch(by_address, low, recipe_sha256="")):
        with pytest.raises(RefusedError, match="give 'offset'"):
            call()
    toml = tmp_path / "p.toml"
    toml.write_text(patch_text(content, f"address = {0x203800 + at['text']}", at["text"]))
    r = runner.invoke(app, ["patch", "anchor", str(toml), str(path), "--toml", str(tmp_path / "new.toml")])
    assert r.exit_code == 3 and "give 'offset'" in r.output and not (tmp_path / "new.toml").exists()

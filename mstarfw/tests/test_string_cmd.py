import json
import struct

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs.resources import Font, StringContainer
from mstarfw.formats import stringformats as sf
from mstarfw.formats.stringset import StringSet, encode_text, entry_kind

runner = CliRunner()


def u(s: str) -> bytes:
    return (s + "\0").encode("utf-16le")


ALIAS0 = b"\x08\x00\x00\x00"


def build(langs=None) -> bytes:
    langs = langs or [
        [u(""), u("Menu"), u("Brightness"), u("Exit"), u("Only English")],
        [u(""), u("Men\u00fc"), ALIAS0, u("Salir"), ALIAS0],
        [u(""), u("\u30e1\u30cb\u30e5\u30fc"), u("\u8f1d\u5ea6"), ALIAS0, u("")],
    ]
    return StringContainer(b"MST\0" + bytes(60), struct.pack(">3I", 0, 0, 0), 0, langs).serialise()


def names(n=3):
    return ",".join(["en", "es", "ja"][:n])


def write(tmp_path, data=None, name="0820.bin"):
    f = tmp_path / name
    f.write_bytes(data or build())
    return f


def run(*args):
    r = runner.invoke(app, [str(a) for a in args])
    return r


def test_entry_kinds():
    assert entry_kind(ALIAS0, 3) == ("alias", 0)
    assert entry_kind(b"\x08\x00\x09\x00", 3)[0] == "broken"
    assert entry_kind(u(""), 3)[0] == "empty" and entry_kind(u("a"), 3)[0] == "literal" and entry_kind(b"a", 3)[0] == "broken"


def test_encode_text_rules():
    assert encode_text("ab") == b"a\0b\0\0\0"
    for bad in ("a\0b", "\bx", "\ud800"):
        with pytest.raises(Exception):
            encode_text(bad)


def test_list_get_and_missing(tmp_path):
    f = write(tmp_path)
    r = run("strings", "list", f, "--lang", "es", "--languages", names(), "--json")
    rows = json.loads(r.output)["data"]["items"]
    assert rows[2] == {"id": "2", "status": "alias:en", "text": "Brightness"}
    r = run("strings", "list", f, "--lang", "es", "--languages", names(), "--missing", "--json")
    assert [x["id"] for x in json.loads(r.output)["data"]["items"]] == ["2", "4"]
    r = run("strings", "get", f, "3", "--languages", names(), "--json")
    assert [x["text"] for x in json.loads(r.output)["data"]["items"]] == ["Exit", "Salir", "Exit"]


def test_set_one_id_in_several_languages_and_outputs_new_file(tmp_path):
    f = write(tmp_path)
    out = tmp_path / "new.bin"
    r = run("strings", "set", f, "2", "--set", "es=Brillo", "--set", "ja=\u660e\u308b\u3055", "--languages", names(), "--out", out)
    assert r.exit_code == 0, r.output
    c = StringContainer.parse(out.read_bytes())
    assert c.text(1, 2) == "Brillo" and c.text(2, 2) == "\u660e\u308b\u3055" and c.text(0, 2) == "Brightness"
    assert c.languages[1][3] == u("Salir")  # untouched entries keep their bytes
    assert run("strings", "set", f, "2", "--set", "es=x", "--languages", names(), "--out", out).exit_code == 3  # no overwrite
    assert f.read_bytes() == build()


def test_set_refuses_unknown_language_and_bad_text(tmp_path):
    f = write(tmp_path)
    assert run("strings", "set", f, "2", "--set", "xx=a", "--languages", names(), "--out", tmp_path / "a.bin").exit_code == 3
    assert run("strings", "set", f, "99", "--set", "es=a", "--languages", names(), "--out", tmp_path / "b.bin").exit_code == 3
    assert run("strings", "set", f, "2", "--set", "es=\bq", "--languages", names(), "--out", tmp_path / "c.bin").exit_code == 3
    assert not (tmp_path / "a.bin").exists()


def test_check_reports_missing_length_and_font(tmp_path):
    f = write(tmp_path)
    font = tmp_path / "f.bin"
    font.write_bytes(synthetic.make_font())  # has A.. only
    r = run("strings", "check", f, "--languages", names(), "--max-chars", "5", "--font", f"en={font}", "--json")
    d = json.loads(r.output)["data"]
    msgs = [i["message"] for i in d["issues"]]
    assert any("missing translation" in m for m in msgs) and any("limit 5" in m for m in msgs) and any("not in the font" in m for m in msgs)
    assert d["missing_own_text"]["0820"] == {"es": 2, "ja": 2}


def test_check_flags_unequal_counts(tmp_path):
    langs = [[u("a"), u("b")], [u("a")]]
    f = write(tmp_path, StringContainer(b"MST\0" + bytes(60), struct.pack(">3I", 0, 0, 0), 0, langs).serialise())
    r = run("strings", "check", f, "--languages", "en,es", "--json")
    assert r.exit_code == 1 and any("different string counts" in i["message"] for i in json.loads(r.output)["data"]["issues"])


@pytest.mark.parametrize("fmt", ["csv", "tsv", "json", "po", "xliff", "xliff2"])
def test_export_then_set_many_is_identity(tmp_path, fmt):
    f = write(tmp_path)
    ex = tmp_path / "ex"
    assert run("strings", "export", f, "--format", fmt, "--out", ex, "--languages", names()).exit_code == 0
    files = sorted(ex.iterdir()) if ex.is_dir() else [ex]
    args = [x for p in files for x in ("--file", p)]
    out = tmp_path / "rt.bin"
    r = run("strings", "set-many", f, *args, "--out", out, "--languages", names())
    assert r.exit_code == 0, r.output
    assert out.read_bytes() == f.read_bytes()


def test_set_many_edit_in_csv_across_languages_with_report(tmp_path):
    f = write(tmp_path)
    csv_in = tmp_path / "in.csv"
    csv_in.write_text("id,en,es,ja,fr\n"
                      "2,Brightness 2,Brillo,,zzz\n"      # en and es change; ja blank; fr unknown language
                      "3,Exit,,,\n"                        # unchanged
                      "77,x,x,x,\n", encoding="utf-8")     # unknown id
    out, rep = tmp_path / "o.bin", tmp_path / "rep.json"
    r = run("strings", "set-many", f, "--file", csv_in, "--out", out, "--report", rep, "--languages", names(), "--allow-problems")
    assert r.exit_code == 0, r.output
    d = json.loads(rep.read_text())
    assert {(c["id"], c["language"]) for c in d["changed"]} == {("2", "en"), ("2", "es")}
    assert d["unknown_languages"] == ["fr"] and d["unknown_ids"][0]["id"] == "77" and d["unchanged"] >= 1
    c = StringContainer.parse(out.read_bytes())
    assert c.text(0, 2) == "Brightness 2" and c.text(1, 2) == "Brillo" and c.text(2, 2) == "\u8f1d\u5ea6"
    # without --allow-problems nothing is written
    out2 = tmp_path / "o2.bin"
    r = run("strings", "set-many", f, "--file", csv_in, "--out", out2, "--languages", names())
    assert r.exit_code == 1 and not out2.exists()


def test_set_many_reports_encoding_problems_and_dry_run(tmp_path):
    f = write(tmp_path)
    j = tmp_path / "in.json"
    j.write_text(json.dumps({"format": "mstarfw-strings-1", "languages": ["en"], "strings": {"1": {"en": "a\u0000b"}, "2": {"en": "ok"}}}))
    out = tmp_path / "x.bin"
    r = run("strings", "set-many", f, "--file", j, "--out", out, "--languages", names(), "--dry-run")
    assert r.exit_code == 0 and not out.exists()
    d = json.loads(r.output)
    assert d["encoding_problems"][0]["id"] == "1" and d["changed"] == 1


def test_inherit_export_resolves_aliases(tmp_path):
    f = write(tmp_path)
    ex = tmp_path / "e.csv"
    run("strings", "export", f, "--format", "csv", "--out", ex, "--languages", names(), "--inherit")
    rows = [l.split(",") for l in ex.read_text().splitlines()]
    assert rows[3][:3] == ["2", "Brightness", "Brightness"]
    plain = tmp_path / "p.csv"
    run("strings", "export", f, "--format", "csv", "--out", plain, "--languages", names())
    assert plain.read_text().splitlines()[3].split(",")[:3] == ["2", "Brightness", ""]


def test_multiple_containers_of_an_image(tmp_path):
    img = synthetic.build_image(partitions={0x820: build(), 0x821: build([[u("A"), u("B")], [u("a"), ALIAS0]])})
    p = tmp_path / "img.bin"
    p.write_bytes(img)
    s = StringSet.load(p, None)
    assert [g.label for g in s.groups] == ["0820", "0821"] and s.multi
    r = run("strings", "get", p, "0821:1", "--json")
    assert r.exit_code == 0, r.output
    assert run("strings", "get", p, "1").exit_code == 3  # ambiguous id
    c = tmp_path / "in.csv"
    c.write_text("id,0820/lang0,0821/lang1\n0820:1,Menu!,\n0821:0,,b\n")
    out = tmp_path / "outdir"
    r = run("strings", "set-many", p, "--file", c, "--out", out)
    assert r.exit_code == 0, r.output
    assert StringContainer.parse((out / "0820.bin").read_bytes()).text(0, 1) == "Menu!"
    assert StringContainer.parse((out / "0821.bin").read_bytes()).text(1, 0) == "b"


def test_resources_command_on_synthetic_image(tmp_path):
    p = tmp_path / "img.bin"
    p.write_bytes(synthetic.build_image())
    r = run("resources", p, "--json")
    kinds = {x["partition"]: x["kind"] for x in json.loads(r.output)["data"]["items"]}
    assert kinds["0820"] == "mst-strings" and kinds["0810"] == "mst-bitmaps" and kinds["0111"] == "tnof-font"


def test_font_check_uses_font_class(tmp_path):
    font = Font.parse(synthetic.make_font())
    s = StringSet.load(write(tmp_path), ["en", "es", "ja"])
    issues = s.check({"en": font})
    assert any("U+" in i["message"] for i in issues)


@pytest.mark.needs_dump
def test_dell_all_languages_check_and_identity(dell_bytes, tmp_path):
    from mstarfw.core import containers

    img = containers.parse_image(dell_bytes)
    part = img.partitions[0x820].content
    f = tmp_path / "0820.bin"
    f.write_bytes(part)
    s = StringSet.load(f)
    assert len(s.groups[0].langs) == 8 and s.groups[0].count() == 334
    assert s.serialise()["0820"] == part
    cat = s.catalog()
    s2 = StringSet.load(f)
    rep = s2.apply(sf.loads(sf.dumps(cat, "json"), "json"))
    assert rep["changed"] == [] and s2.serialise()["0820"] == part
    cat.set("5", "de", "Eingang")
    cat.set("5", "ja", "\u5165\u529b")
    rep = s2.apply(cat)
    assert len(rep["changed"]) == 2 and StringContainer.parse(s2.serialise()["0820"]).text(3, 5) == "Eingang"

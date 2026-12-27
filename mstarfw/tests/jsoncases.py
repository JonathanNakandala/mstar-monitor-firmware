"""Sample invocations for the report-option tests: one entry per command, built on the synthetic image (offline, no real firmware).

`build(tmp)` returns {command name: argv}; a command with several shapes uses "name#variant". Every argv is run with `--json`
appended. Writing commands get fresh --out paths below `tmp`. Add the entry for each new command here (the coverage test in
test_json_everywhere.py names the commands that still lack one).
"""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app


def _u(s: str) -> bytes:
    return (s + "\0").encode("utf-16le")


def build(tmp: Path) -> dict[str, list[str]]:
    img, img2, dough = tmp / "img.bin", tmp / "img2.bin", tmp / "dough.bin"
    img.write_bytes(synthetic.build_image())
    img2.write_bytes(synthetic.build_image(app_size=7000))
    dough.write_bytes(synthetic.build_dough_like())
    CliRunner().invoke(app, ["extract", str(img), "--out", str(tmp / "x")])
    parts = tmp / "x" / "parts"
    bmp, strs, font, font2 = parts / "0810.bin", parts / "0820.bin", parts / "0111.bin", tmp / "font2.bin"
    font2.write_bytes(synthetic.make_font(3))
    (tmp / "arch").mkdir()
    (tmp / "arch" / "a.bin").write_bytes(synthetic.build_image())
    png = next((tmp / "x").rglob("bmp_000_8x6_ARGB1555.png"))
    (tmp / "glyph.png").write_bytes(b"")  # placeholder, replaced below
    CliRunner().invoke(app, ["font", "glyph", str(font), "--index", "0", "--scale", "1", "--out", str(tmp / "g.png")])
    CliRunner().invoke(app, ["font", "export", str(font), "--out", str(tmp / "fexp")])
    CliRunner().invoke(app, ["bitmaps", "export", str(bmp), "--out", str(tmp / "bexp")])
    (tmp / "set.json").write_text('{"format": "mstarfw-strings-1", "languages": ["en"], "strings": {"1": {"en": "Menu"}}}')
    S, L = str(strs), ["--languages", "en,es"]
    o = lambda n: str(tmp / n)  # noqa: E731  (a fresh output path)
    return {
        "identify": ["identify", str(img)],
        "identify#archive": ["identify", "--archive", str(tmp / "arch")],
        "list": ["list", str(img)],
        "triage": ["triage", str(img)],
        "report": ["report", str(img), "--out", o("report.html")],
        "classify": ["classify", str(img)],
        "pm mirror": ["pm", "mirror", str(img)],
        "code interrupts": ["code", "interrupts", str(img)],
        "rawstrings": ["rawstrings", str(img), "--family", "ktc-m27p20p", "-o", str(tmp / "rawstrings_sample.txt")],
        "extract": ["extract", str(img), "--out", o("e1")],
        "verify": ["verify", str(img)],
        "encode": ["encode", str(bmp), "--index", "0", "--png", str(png), "--out", o("enc.bin")],
        "replace": ["replace", str(img), "--part", "0810", "--content", str(bmp), "--out", o("rep.bin")],
        "edid": ["edid", str(img)],
        "components": ["components", str(img)],
        "matrix": ["matrix", str(img), str(img2), "--only", "identity"],
        "gamut": ["gamut", "--red", "0.64,0.33", "--green", "0.30,0.60", "--blue", "0.15,0.06"],
        "resources": ["resources", str(img)],
        "tables list": ["tables", "list", str(img)],
        "tables extract": ["tables", "extract", str(img), "--out", o("t1")],
        "tables compare": ["tables", "compare", str(img), str(img)],
        "strings list": ["strings", "list", S, *L],
        "strings get": ["strings", "get", S, "1", *L],
        "strings set": ["strings", "set", S, "1", "--set", "es=Hola", "--out", o("s1.bin"), *L],
        "strings check": ["strings", "check", S, *L],
        "strings export": ["strings", "export", S, "--format", "json", "--out", o("s1.json"), *L],
        "strings set-many": ["strings", "set-many", S, "--file", str(tmp / "set.json"), "--out", o("s2.bin"), *L],
        "bitmaps list": ["bitmaps", "list", str(bmp)],
        "bitmaps export": ["bitmaps", "export", str(bmp), "--out", o("b1")],
        "bitmaps import": ["bitmaps", "import", str(bmp), str(tmp / "bexp"), "--out", o("b2.bin")],
        "app-strings list": ["app-strings", "list", str(img)],
        "app-strings export": ["app-strings", "export", str(img), "--out", o("a1.json")],
        "app-strings glyphs": ["app-strings", "glyphs", str(img)],
        "app-strings menu": ["app-strings", "menu", str(img)],
        "app-strings menu-export": ["app-strings", "menu-export", str(img), "--out", o("a2.json")],
        "app-strings menu-import": ["app-strings", "menu-import", str(img), str(tmp / "set.json"), "--column", "0", "--out", o("a3.bin")],
        "app-strings menu-glyphs":["app-strings", "menu-glyphs", str(img)],
        "font info": ["font", "info", str(font)],
        "font map": ["font", "map", str(img)],
        "font cjk-map": ["font", "cjk-map", str(img)],
        "font sheet": ["font", "sheet", str(font), "--out", o("f1.png")],
        "font glyph": ["font", "glyph", str(font), "--index", "0", "--out", o("f2.png")],
        "font set-glyph": ["font", "set-glyph", str(font), "--index", "0", "--png", str(tmp / "g.png"), "--out", o("f3.bin")],
        "font export": ["font", "export", str(font), "--out", o("f4")],
        "font import": ["font", "import", str(tmp / "fexp"), "--template", str(font), "--out", o("f5.bin")],
        "font to-bdf": ["font", "to-bdf", str(font), "--out", o("f6.bdf")],
        "font to-psf": ["font", "to-psf", str(font), "--out", o("f7.psf")],
        "font diff": ["font", "diff", str(font), str(font2)],
        "font remove": ["font", "remove", str(font), "--codes", "0x41", "--out", o("f8.bin")],
        "font coverage": ["font", "coverage", str(font), "--text", "ABC"],
        "compare partitions": ["compare", "partitions", str(img), str(img2)],
        "compare resources": ["compare", "resources", str(img), str(img2)],
        "compare runs": ["compare", "runs", str(img), str(img2), "--min-run", "128"],
        "compare summary": ["compare", "summary", str(img), str(img2)],
        "map": ["map", str(img)],
        "preflight": ["preflight", str(img)],
        "fixcrc": ["fixcrc", str(img)],
        "patch diff": ["patch", "diff", str(img), str(img2)],
        "toolchain": ["toolchain", str(img)],
        "where": ["where", "Brightness", str(img)],
        "unpack": ["unpack", str(img), o("unpacked")],
        "check": ["check", str(img)],
        "board check": ["board", "check"],
        "board status": ["board", "status"],
        "board new": ["board", "new", str(img), "--into", o("draft")],
    }

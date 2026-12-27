from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app

r = CliRunner()


def test_font_commands(tmp_path):
    for name, data in (("two", synthetic.make_font(2)), ("tight", synthetic.make_tight_font(6))):
        src = tmp_path / f"{name}.bin"
        src.write_bytes(data)
        assert r.invoke(app, ["font", "info", str(src)]).exit_code == 0
        assert r.invoke(app, ["font", "sheet", str(src), "--out", str(tmp_path / f"{name}_sheet.png")]).exit_code == 0
        g = tmp_path / f"{name}_g.png"
        res = r.invoke(app, ["font", "glyph", str(src), "--index", "0", "--scale", "1", "--out", str(g)])
        assert res.exit_code == 0, res.output
        # unchanged glyph round-trips to identical bytes
        out = tmp_path / f"{name}_out.bin"
        res = r.invoke(app, ["font", "set-glyph", str(src), "--index", "0", "--png", str(g), "--out", str(out)])
        assert res.exit_code == 0, res.output
        assert out.read_bytes() == data
        # refuses to overwrite
        assert r.invoke(app, ["font", "set-glyph", str(src), "--index", "0", "--png", str(g), "--out", str(out)]).exit_code == 3

"""Golden snapshots of the CLI on the synthetic images.

One test per command; each loops over both images and compares with tests/golden/<command>/<label>.txt, so a
deliberate behaviour change in a command fails exactly one test. Update with:

    cd <repo> && poetry run pytest mstarfw/tests/test_golden.py --update-golden     # then review the git diff
"""

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.image import identify
from mstarfw.image.model import FirmwareImage

pytestmark = pytest.mark.golden
runner = CliRunner()


def run(args) -> str:
    r = runner.invoke(app, [str(a) for a in args])
    err, advice, _ = r.stderr.partition("\nwhat to do next")  # its text depends on what is installed: see test_guide.py
    return f"exit={r.exit_code}\n--stdout--\n{r.stdout}\n--stderr--\n{err}" + ("\n(advice)" if advice else "")


def subjects(tmp_path):
    """label -> firmware file path of the synthetic images."""
    out = {}
    for label, data in (("synthetic", synthetic.build_image()), ("synthetic-dough", synthetic.build_dough_like())):
        p = tmp_path / f"{label}.bin"
        p.write_bytes(data)
        out[label] = p
    return out


def each(golden, tmp_path, command, build_args):
    for label, path in subjects(tmp_path).items():
        args = build_args(label, path)
        if args is not None:
            golden.compare(f"{command}/{label}", run(args))
    golden.assert_ok()


def test_identify(golden, tmp_path):
    each(golden, tmp_path, "identify", lambda label, p: ["identify", p])


def test_list(golden, tmp_path):
    each(golden, tmp_path, "list", lambda label, p: ["list", p])


def test_check(golden, tmp_path):
    each(golden, tmp_path, "check", lambda label, p: ["check", p])


def test_flash_plan(golden, tmp_path):
    def args(label, p):
        data = bytearray(identify.read_firmware(p))
        data[len(data) // 2] ^= 1
        mod = tmp_path / f"{label}-mod.bin"
        mod.write_bytes(bytes(data))
        return ["flash-plan", p, mod]

    each(golden, tmp_path, "flash-plan", args)


def test_tables_list(golden, tmp_path):
    each(golden, tmp_path, "tables-list", lambda label, p: ["tables", "list", p])


def test_font_info(golden, tmp_path):
    def args(label, p):
        img = FirmwareImage.parse(identify.read_firmware(p))
        fonts = [x for x in img.parts if x.kind == "tnof-font" and x.content]
        if not fonts:
            return None
        f = tmp_path / f"{label}-{fonts[0].label()}.bin"
        f.write_bytes(fonts[0].content)
        return ["font", "info", f]

    each(golden, tmp_path, "font-info", args)


def test_strings_list(golden, tmp_path):
    each(golden, tmp_path, "strings-list", lambda label, p: ["strings", "list", p])


def test_compare_summary(golden, tmp_path):
    subs = subjects(tmp_path)
    golden.compare("compare-summary/all", run(["compare", "summary", *subs.values()]))
    golden.assert_ok()


def test_patched_copy_fixture_differs_and_is_valid(synth, synth_patched):
    assert synth_patched != synth and all(FirmwareImage.parse(synth_patched).checks().values())


def test_strings_coverage(golden, tmp_path):
    def args(label, p):
        img = FirmwareImage.parse(identify.read_firmware(p))
        return ["strings", "coverage", p, "--no-color"] if any(x.kind == "mst-strings" for x in img.parts if not x.opaque) else None

    each(golden, tmp_path, "strings-coverage", args)


def test_strings_cost(golden, tmp_path):
    from mstarfw.formats import langpack as lp

    def args(label, p):
        img = FirmwareImage.parse(identify.read_firmware(p))
        if not any(x.kind == "mst-strings" for x in img.parts if not x.opaque):
            return None
        ss = lp.string_set_of(img)
        g = ss.groups[0]
        f = tmp_path / f"cost-{label}.csv"  # a deterministic one-cell edit: the first language's string 3 plus a character
        f.write_text(f"id,{ss.columns()[0]}\n{ss.key(g, 3)},{g.resolve(0, 3)}x\n")
        return ["strings", "cost", p, f, "--acknowledge-possible-signature", "--no-color"]

    each(golden, tmp_path, "strings-cost", args)


def test_bitmappack_check(golden, tmp_path):
    def args(label, p):
        img = FirmwareImage.parse(identify.read_firmware(p))
        return ["bitmappack", "check", p, "--no-color"] if any(x.kind == "mst-bitmaps" for x in img.parts if not x.opaque) else None

    each(golden, tmp_path, "bitmappack-check", args)

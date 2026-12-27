"""String cost, suggestions, --fit and equivalent encodings (synthetic tier, plus the real Dell 0820 slow tier)."""

import json
import random

import pytest
from typer.testing import CliRunner

from mstarfw.cli import app
from mstarfw.codecs import gzip133
from mstarfw.formats import langpack as lp
from mstarfw.image import langcost
from mstarfw.image.model import FirmwareImage
from mstarfw.report import validate
from test_langpack import (
    strings_image,  # same synthetic builder as the language-pack tests
)

runner = CliRunner()


def cli(*args):
    return runner.invoke(app, [str(a) for a in args])


def rnd(n, seed=1):
    r = random.Random(seed)
    return "".join(r.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(n))


def test_shorten_candidates_only_propose_and_keep_placeholders():
    got = dict(lp.shorten_candidates("Reset %d now.  ", {"Brightness.", "Cont."}))
    assert got["drop-trailing-punctuation"] == "Reset %d now" and got["collapse-spaces"] == "Reset %d now. "
    assert lp.shorten_candidates("Contrast", {"Cont."}) == [("abbreviation Contrast->Cont.", "Cont.")]
    assert lp.shorten_candidates("plain") == []
    assert lp.parse_priority("# c\n7\n3 en, # x\n\n") == [("7", None), ("3", "en")]


def test_cost_matches_reencoding_and_budget_arithmetic(tmp_path):
    src, data = strings_image(tmp_path)
    f = tmp_path / "e.csv"
    f.write_text("id,lang0\n3,Quit\n4,UVW\n")
    r = cli("strings", "cost", src, f, "--json")
    assert r.exit_code in (0, 1), r.stdout  # 1 when the tight synthetic slot is over budget
    rep = json.loads(r.stdout)
    validate(rep)
    g = rep["data"]["cost"]["groups"]["0820"]
    img = FirmwareImage.parse(data)
    assert g["base_stream"] == len(gzip133.compress(img.part(0x820).content, 9))  # measured by re-encoding, as the writer does
    assert g["need_after"] == g["together_stream"] + langcost.OVERHEAD and g["headroom_after"] == g["slot"] - g["need_after"]
    assert g["interaction"] == g["together_cost"] - g["sum_of_alone"]
    assert len(rep["data"]["cost"]["edits"]) == 2 and all(e["method"] == "gzip133" for e in rep["data"]["cost"]["edits"])
    assert rep["data"]["written"] is None


def test_dry_run_prints_cost_and_import_without_it_is_unchanged(tmp_path):
    src, _ = strings_image(tmp_path)
    f = tmp_path / "e.csv"
    f.write_text("id,lang0\n3,Quit\n")
    out = cli("strings", "import", src, f, "--dry-run").stdout
    assert "Slot budget" in out and "Cost per edit" in out
    new = tmp_path / "n.bin"
    assert "Slot budget" not in cli("strings", "import", src, f, "--out-image", new).stdout and new.exists()


def over_budget_csv(tmp_path):
    f = tmp_path / "big.csv"
    f.write_text("id,lang0\n1,%s\n3,%s...\n4,%s!!!\n" % ("Menu %d " + rnd(300, 1), rnd(300, 2), rnd(300, 3)))
    return f


def test_over_budget_explains_cost_suggestions_encoders_and_growth(tmp_path):
    src, _ = strings_image(tmp_path)
    f = over_budget_csv(tmp_path)
    r = cli("strings", "import", src, f, "--out-image", tmp_path / "n.bin", "--json")
    rep = json.loads(r.stdout)
    assert r.exit_code == 1 and not (tmp_path / "n.bin").exists()
    d = rep["data"]
    assert d["cost"]["groups"]["0820"]["over"] and d["cost"]["groups"]["0820"]["first_over_edit"]["id"]
    s = d["suggestions"]["0820"]
    kinds = {c["kind"] for c in s["candidates"]}
    assert kinds <= {"drop-trailing-punctuation", "collapse-spaces"} and all(c["saves_bytes"] > 0 for c in s["candidates"])
    assert "drop_instead" in s or s["fits_with_chosen"]
    assert d["encoders"]["0820"][0]["size"] <= min(e["size"] for e in d["encoders"]["0820"] if e["stock"])
    gr = d["slot_growth"]["0820"]
    assert gr["free_after_slot"] == 0 and gr["growth"] > 0 and gr["next_partition"]


def test_fit_keeps_priority_edits_drops_the_rest_and_never_rewrites(tmp_path):
    src, data = strings_image(tmp_path)
    f = tmp_path / "e.csv"
    f.write_text("id,lang0\n1,%s\n3,%s\n4,Small\n" % ("Menu %d " + rnd(400, 5), rnd(400, 6)))
    pri = tmp_path / "p.txt"
    pri.write_text("4\n3\n1\n")
    new = tmp_path / "n.bin"
    r = cli("strings", "import", src, f, "--fit", "--priority", pri, "--out-image", new, "--json")
    rep = json.loads(r.stdout)
    assert r.exit_code == 0, r.stdout[-800:]
    dropped = {x["id"] for x in rep["data"]["dropped"]}
    assert "4" not in dropped
    from mstarfw.codecs.resources import StringContainer
    c = StringContainer.parse(FirmwareImage.parse(new.read_bytes()).part(0x820).content)
    assert c.text(0, 4) == "Small"  # kept edits are the user's text, verbatim
    for sid in dropped:
        assert c.text(0, int(sid)) == StringContainer.parse(FirmwareImage.parse(data).part(0x820).content).text(0, int(sid))
    assert all(FirmwareImage.parse(new.read_bytes()).checks().values())


def test_smallest_encoder_is_never_larger_and_stays_valid(tmp_path):
    from mstarfw.codecs import deflate

    d = (b"menu item brightness contrast " * 300) + bytes(range(256))
    best = langcost.smallest_stream(d)
    assert len(best) <= len(gzip133.compress(d, 9)) and deflate.inflate(best)[0] == d
    rows = langcost.encoders(d)
    assert rows[0]["size"] == len(best) or rows[0]["size"] <= len(best)


@pytest.mark.needs_dump
def test_real_dell_cost_budget_and_slot_growth(tmp_path):
    from imagelib import DELL

    if not DELL.exists():
        pytest.skip("Dell dump absent")
    img = FirmwareImage.read(DELL)
    c0 = lp.string_set_of(img).groups[0].container
    f = tmp_path / "d.csv"
    f.write_text("id,en\n2,%sx\n3,%sx\n" % (c0.text(0, 2), c0.text(0, 3)))
    r = cli("strings", "cost", DELL, f, "--acknowledge-possible-signature", "--json")
    d = json.loads(r.stdout)["data"]
    g = d["cost"]["groups"]["0820"]
    assert g["slot"] == 23312 and g["base_stream"] == 23302 and g["free_before"] == 2 and g["reproduces_stored"]
    assert g["interaction"] == g["together_cost"] - g["sum_of_alone"]
    if g["over"]:
        gr = d["slot_growth"]["0820"]
        assert gr["free_after_slot"] == 0 and gr["next_partition"] == "0880"  # no free bytes after the slot
        assert any(x["id"] == "sizes" and x["status"] == "FAIL" for x in gr["preflight"])  # the dump fills the whole flash

"""`mstarfw code` on a made-up program (`data/code_demo.s`), and on real files where they are present."""

import csv
import json

import pytest
from typer.testing import CliRunner

import aeonasm
from mstarfw import protected, protected_layout
from mstarfw.cli import app
from mstarfw.core.errors import RefusedError
from mstarfw.image import codescan, leftout, search

runner = CliRunner()
built = pytest.mark.skipif(not hasattr(codescan._native, "code_scan"), reason="mstar_native with code_scan is not built (see mstar-py/README.md)")


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    data, labels = aeonasm.demo_image()
    path = tmp_path_factory.mktemp("code") / "demo.bin"
    path.write_bytes(data)
    return path, labels


def run(*args, code=0):
    r = runner.invoke(app, ["code", *map(str, args)])
    assert r.exit_code == code, r.output
    return r.stdout


def data_of(*args, code=0):
    return json.loads(run(*args, "--json", code=code))["data"]


@built
def test_every_function_is_found_and_no_case_or_data(demo):
    path, at = demo
    found = {s["address"]: s["kind"] for s in data_of("starts", path)["starts"]}
    want = {"main": "guess", "greet": "called", "print": "called", "choose": "called", "leaf": "called", "listed": "pointer", "alone": "guess"}
    assert found == {at[name]: kind for name, kind in want.items()}


@built
def test_the_load_address_is_judged(demo, tmp_path):
    path, _ = demo
    s = data_of("summary", path)
    assert s["load_address"]["verdict"] == "fits" and s["load_address"]["hits"] == 8 and s["load_address"]["best_other_hits"] <= 4
    assert len(s["areas"]) == 1
    wrong = data_of("summary", path, "--load-address", "0x204000", code=1)["load_address"]
    assert (wrong["verdict"], wrong["best_other"], wrong["stated"]) == ("wrong", aeonasm.BASE, aeonasm.BASE)
    text = run("summary", path, "--load-address", "0x204000", code=1)
    assert "looks wrong" in text and f"--load-address {aeonasm.BASE:#x}" in text
    # an image whose descriptor and program disagree
    moved = tmp_path / "moved.bin"
    moved.write_bytes(aeonasm.demo_image(0x300000)[0])
    assert data_of("summary", moved, code=1)["load_address"]["best_other"] == 0x300000
    assert "--load-address 0x300000" in run("summary", moved, code=1)


@pytest.mark.parametrize(("hits", "other", "verdict"), [(8, 4, "fits"), (8, 5, "unclear"), (7, 0, "unclear"), (0, 7, "unclear"), (0, 8, "wrong"), (4, 8, "wrong"), (5, 8, "unclear")])
def test_the_verdict_needs_enough_and_a_clear_lead(hits, other, verdict):
    assert codescan.Fit(100, 100, hits, 0, other).verdict == verdict


def test_the_suggested_text_is_not_about_copy_protection():
    assert codescan.example_text(["Short", "HDCP is a much longer one", "a Cipher, longer too", "0x12 also longer", "line\nbreak and more"]) == "Short"
    assert codescan.example_text(["hdcp only"]) is None


@built
def test_refs_of_a_text(demo):
    path, at = demo
    (hello,) = data_of("refs", path, "FROM NOW")["found"]
    assert hello["address"] == at["hello"] and hello["text"] == "HELLO FROM NOWHERE"
    (use,) = hello["uses"]
    assert (use["at"], use["how"], use["function"]) == (at["greet"] + 6, "builds it", at["greet"])
    assert data_of("refs", path, "from now", code=1)["found"] == []
    assert len(data_of("refs", path, "from now", "-i")["found"]) == 1
    assert "where 'from now'" in run("refs", path, "from now", code=1)
    (orphan,) = data_of("refs", path, "nobody uses")["found"]
    assert orphan["uses"] == [] and "Not found does not mean unused" in run("refs", path, "nobody uses")


@built
def test_refs_through_a_list(demo):
    path, at = demo
    (entry,) = data_of("refs", path, "Menu entry B")["found"]
    word, code = sorted(entry["uses"], key=lambda u: u["how"], reverse=True)
    assert (word["how"], word["at"]) == ("data word", at["menu"] + 4)
    assert (code["function"], code["list"]) == (at["leaf"], at["menu"])


@built
def test_refs_of_an_address(demo):
    path, at = demo
    uses = data_of("refs", path, hex(at["print"]))["found"][0]["uses"]
    assert len(uses) == 9 and {u["how"] for u in uses} == {"calls"}
    ram = data_of("refs", path, "0x450010")["found"][0]
    assert ram["place"].startswith("outside the application") and [u["function"] for u in ram["uses"]] == [at["greet"]]
    assert not data_of("refs", path, "0x45000e")["found"][0]["uses"]
    assert len(data_of("refs", path, "0x45000e", "--span", "4")["found"][0]["uses"]) == 1
    assert data_of("refs", path, "0x450010", "--text", code=1)["found"] == []


@built
def test_function(demo):
    path, at = demo
    f = data_of("function", path, hex(at["greet"] + 5))
    assert f["function"]["address"] == at["greet"] and f["function"]["end"] == at["print"]
    assert [u["function"] for u in f["used_by"]] == [at["main"]]
    assert {c["target"] for c in f["calls"]} == {at["print"]} and len(f["texts"]) == 8
    assert [a["target"] for a in f["addresses"]] == [0x450010]
    assert data_of("function", path, hex(at["case_b"]))["function"]["address"] == at["choose"]
    assert "no function was found there" in runner.invoke(app, ["code", "function", str(path), hex(at["hello"])]).output
    run("function", path, hex(at["hello"]), code=3)
    run("function", path, "greet", code=2)


@built
def test_the_export_is_what_ghidra_prepare_and_where_read(demo, tmp_path):
    path, at = demo
    tsv = tmp_path / "starts.tsv"
    out = run("starts", path, "--tsv", tsv)
    rows = list(csv.DictReader(tsv.read_text().splitlines(), delimiter="\t"))
    assert [int(r["runtime"], 16) for r in rows] == sorted(at[n] for n in ("main", "greet", "print", "choose", "leaf", "listed", "alone"))
    run("starts", path, "--tsv", tsv, code=3)  # never overwritten
    named = search.enclosing(search.load_index(tsv), at["greet"] + 5 - codescan.LABEL_SHIFT)
    assert named is not None and named.name == f"fn_{at['greet']:08x}"
    command = next(line for line in out.splitlines() if line.startswith("Next: ")).removeprefix("Next: mstarfw ").split()
    command[command.index("--out-dir") + 1] = str(tmp_path / "g")
    done = runner.invoke(app, [*command, "--json"])
    assert done.exit_code == 0, done.output
    plan = json.loads((tmp_path / "g" / "ghidra_plan.json").read_text())
    assert [f["run"] for f in plan["functions"]] == [int(r["runtime"], 16) for r in rows]
    assert data_of("starts", path, "--kind", "called")["starts"][0]["address"] == at["greet"]
    run("starts", path, "--kind", "sure", code=2)


@built
def test_protected_areas_stay_closed(demo, monkeypatch):
    path, at = demo
    lo, hi = at["print"] - aeonasm.BASE, at["choose"] - aeonasm.BASE
    text = at["hello"] - aeonasm.BASE
    ranges = [protected.Range("t", "t", "hdcp", "image", "ap-code", "code", at["print"], at["choose"], "test", tag="[C]"),
              protected.Range("t", "t", "hdcp", "image", "app-offset", "text", text, text + 19, "test"),
              protected.Range("t", "t", "dangerous", "image", "app-offset", "open", 0x40, 0x50, "test")]
    monkeypatch.setattr(protected_layout, "match", lambda data: ("t", ranges, []))
    seen = {}

    class Spy:
        @staticmethod
        def code_scan(blob, base, closed):
            seen["blob"], seen["closed"] = blob, closed
            return real.code_scan(blob, base, closed)

    real = codescan._native
    monkeypatch.setattr(codescan, "_native", Spy)
    s = data_of("starts", path)
    assert seen["closed"] == [(lo, hi), (text, text + 19)]
    assert not any(seen["blob"][lo:hi]) and not any(seen["blob"][text : text + 19]) and b"Goodbye" in seen["blob"]
    assert [(a["address"], a["bytes"], a["grade"]) for a in s["left_out"]] == [
        (at["print"], hi - lo, leftout.COPY), (at["hello"], 19, leftout.CAUTION)]
    assert at["print"] not in {x["address"] for x in s["starts"]} and at["greet"] in {x["address"] for x in s["starts"]}
    f = data_of("function", path, hex(at["greet"]))
    assert f["calls"] == [] and at["hello"] not in {u["target"] for u in f["addresses"]}
    assert data_of("refs", path, "HELLO", code=1)["found"] == []
    for address in (at["print"], at["hello"]):
        run("refs", path, hex(address), code=3)
        run("function", path, hex(address), code=3)


@built
def test_protected_registers_stay_closed(demo):
    r = protected.register_refusals()[0]
    code, _ = codescan.read(demo[0])
    for address in (r.start, 0xA0000000 + 2 * r.start - (r.start & 1)):
        assert leftout.register(address)
        with pytest.raises(RefusedError):
            code.uses(address, address + 1)
    assert leftout.register(0x450010) is None


@pytest.mark.parametrize("module", [None, object()])
def test_without_the_compiled_module_it_says_how_to_build_it(demo, monkeypatch, module):
    monkeypatch.setattr(codescan, "_native", module)
    r = runner.invoke(app, ["code", "summary", str(demo[0])])
    assert r.exit_code == 3 and "maturin develop" in r.output


def test_a_file_that_is_no_image_is_an_error(tmp_path):
    (tmp_path / "x").write_bytes(bytes(5000))
    r = runner.invoke(app, ["code", "summary", str(tmp_path / "x"), "--json"])
    assert r.exit_code == 3 and "error" in json.loads(r.stdout)


@built
def test_real_images(real_image, tmp_path):
    """The load address of every known image is confirmed, a wrong one is refuted, and the code is one closed stretch."""
    label, data = real_image
    path = tmp_path / "image.bin"
    path.write_bytes(data)
    code, stated = codescan.read(path)
    assert code.fit.verdict == "fits", label
    assert len(code.areas) == 1 and len(code.starts) > 2000
    assert sum(s.kind == "guess" for s in code.starts) < len(code.starts) / 50
    wrong, _ = codescan.read(path, base=stated + 0x1000)
    assert wrong.fit.verdict == "wrong" and wrong.fit.other == stated

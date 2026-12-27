"""gate_cache.py: every input of a stock result is in its key, so a changed input misses. No emulator: a small made-up tree."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare  # noqa: E402
import gate_cache  # noqa: E402

RECIPES = "firmware/recipes"
# Every file below is an input: changing any one must change the key.
INPUTS = [
    "bin/emu", "bin/examples/recipe_probe",
    f"{RECIPES}/gate.py", f"{RECIPES}/gate_run.py", f"{RECIPES}/gate_cache.py", f"{RECIPES}/gate_noise.py",
    f"{RECIPES}/compare.py", f"{RECIPES}/image.py", f"{RECIPES}/scenarios/fald_step.py", f"{RECIPES}/overscan/signals.py",
    *gate_cache.IMPORTED,
    "stock.bin", "app.bin", "table.json",
    "emulator-rs/data/boards/dell-up2718q/registers.json", "emulator-rs/data/boards/refused_spans.json",
    "emulator-rs/data/settings/a.json", "emulator-rs/data/scenarios/s.jsonl",
    "elsewhere/board.json", "elsewhere/beside.bin",
    "simulators/fald_sim/algorithm.py",
]
SERVE = {"name": "s", "kind": "serve", "file": "emulator-rs/data/scenarios/s.jsonl"}
PYTHON = {"name": "p", "kind": "python", "module": "scenarios/fald_step.py", "args": {"modes": ["normal"]}}


@pytest.fixture
def tree(tmp_path, monkeypatch):
    for name in INPUTS:
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
    (tmp_path / "emulator-rs/data/scenarios/s.jsonl").write_text('# c\n{"op": "load", "board": "elsewhere/board.json"}\n')
    (tmp_path / "elsewhere/board.json").write_text('{"table": "beside.bin"}')
    monkeypatch.setattr(compare, "ROOT", tmp_path)
    monkeypatch.setattr(compare, "HERE", tmp_path / RECIPES)
    monkeypatch.setattr(compare, "STOCK", tmp_path / "stock.bin")
    monkeypatch.setattr(compare, "DUMP", tmp_path / "dump.bin")
    monkeypatch.setattr(compare, "APP", tmp_path / "app.bin")
    for name in list(gate_cache.os.environ):
        if name.startswith("EMU"):
            monkeypatch.delenv(name)
    return tmp_path


@pytest.fixture(autouse=True)
def numpy_version(monkeypatch):
    monkeypatch.setattr(gate_cache.metadata, "version", lambda name: "0")


def key(tree, scenario=PYTHON, skew=0, table="table.json"):
    # The python kind has the most inputs; the scenario file is one of them when the scenario names it.
    both = {**scenario, "also": SERVE["file"]}
    return gate_cache.stock_key(both, tree / "bin", tree / table if table else None, skew)


@pytest.mark.parametrize("name", INPUTS)
def test_a_changed_input_misses(tree, name):
    before = key(tree)
    with (tree / name).open("a") as f:
        f.write("\n# changed\n")
    assert key(tree) != before


@pytest.mark.parametrize("name", ["emulator-rs/data/boards/new.json", "simulators/fald_sim/new.py", f"{RECIPES}/new.py"])
def test_a_new_file_misses(tree, name):
    before = key(tree)
    (tree / name).write_text("y")
    assert key(tree) != before


def test_scenario_skew_table_and_environment_miss(tree, monkeypatch):
    before = key(tree)
    assert key(tree, skew=3) != before != key(tree, skew=-3)
    assert key(tree, {**PYTHON, "args": {"modes": ["vivid"]}}) != before
    assert key(tree, table=None) != before
    monkeypatch.setenv("EMU_CACHE_MAX_MB", "1")
    assert key(tree) != before
    monkeypatch.setenv("EMU_CACHE_MAX_MB", "2")
    assert key(tree) != before
    monkeypatch.delenv("EMU_CACHE_MAX_MB")
    assert key(tree) == before
    other = tree / "other_table.json"
    other.write_text("one")
    monkeypatch.setenv("EMU_REGISTERS_JSON", str(other))
    one = key(tree)
    other.write_text("two")
    assert before != one != key(tree)


@pytest.mark.parametrize("what", ["schema", "python", "numpy"])
def test_versions_miss(tree, monkeypatch, what):
    before = key(tree)
    if what == "schema":
        monkeypatch.setattr(gate_cache, "SCHEMA", "other")
    elif what == "python":
        monkeypatch.setattr(gate_cache.sys, "version", "other")
    else:
        monkeypatch.setattr(gate_cache.metadata, "version", lambda name: "1")
    assert key(tree) != before


def test_what_is_no_input_keeps_the_key(tree):
    """Patch-side files and the place of the register table (a per-patch run folder) do not split the cache."""
    before = key(tree)
    (tree / "other_patch").mkdir()
    (tree / "other_patch" / "pokes.json").write_text("[]")
    (tree / "other_patch" / "table.json").write_text((tree / "table.json").read_text())
    (tree / f"{RECIPES}/tests").mkdir()
    (tree / f"{RECIPES}/tests/test_gate.py").write_text("y")
    (tree / "emulator-rs/data/scenarios/other.jsonl").write_text("y")
    assert key(tree, table="other_patch/table.json") == before


def test_stored_result_is_reused_until_an_input_changes(tree):
    runs = []

    def run():
        runs.append(1)
        return {"obs": {"a": len(runs)}, "errors": {}}

    def get(use=True):
        return gate_cache.cached(tree / "cache", SERVE, tree / "bin", None, use, 0, run)

    assert get() == {"obs": {"a": 1}, "errors": {}}
    assert get() == {"obs": {"a": 1}, "errors": {}, "cached": True}
    assert get(use=False)["obs"] == {"a": 2} and get()["obs"] == {"a": 2}
    (tree / "bin" / "emu").write_text("rebuilt")
    assert get()["obs"] == {"a": 3}
    assert not list((tree / "cache").glob("*.tmp"))


@pytest.mark.parametrize("fault", ["errors", "input changed during the run", "damaged entry"])
def test_what_is_not_kept(tree, fault):
    runs = []

    def run():
        runs.append(1)
        if fault == "input changed during the run" and len(runs) == 1:
            (tree / "bin" / "emu").write_text("rebuilt under us")
        return {"obs": {}, "errors": {"s": "stopped"} if fault == "errors" else {}}

    def get():
        return gate_cache.cached(tree / "cache", SERVE, tree / "bin", None, True, 0, run)

    get()
    if fault == "input changed during the run":
        (tree / "bin" / "emu").write_text("x")
    if fault == "damaged entry":
        next((tree / "cache").glob("*.json")).write_text("{")
    assert "cached" not in get() and len(runs) == 2


def test_fresh_and_stored_results_have_the_same_types(tree, monkeypatch):
    """A tuple a python scenario returns must not differ from the list read back from the cache."""
    import gate_run

    def all_(self, scenarios):
        self.obs["p/pair"] = (1, 2)
        return self

    monkeypatch.setattr(compare.Run, "all", all_)
    res = gate_run.run_one("patched", tree / "stock.bin", PYTHON, tree, tree / "bin", None, [])
    assert res["obs"]["p/pair"] == [1, 2]


def test_probe_register_records_follow_the_noise_rule():
    """Their order digest moves with timing; a value that stock does not vary stays judged."""
    import gate_noise

    k = "gate_regs_hdr/regs/0xa0205e10@1a"
    a = {"writes": 3, "last": 130, "first": [2, 130], "seq": "aa"}
    moved = {**a, "seq": "bb"}
    stock, patched, notes = gate_noise.denoise([{k: a}, {k: moved}], {k: {**a, "seq": "cc"}})
    assert stock == patched and notes["partly_judged"]
    stock, patched, _ = gate_noise.denoise([{k: a}, {k: moved}], {k: {**a, "last": 7}})
    assert stock != patched  # another value written is still seen
    stock, patched, _ = gate_noise.denoise([{k: a}, {k: a}], {k: moved})
    assert stock != patched  # an order that stock repeats is still judged
    for gone, extra in ({k: a}, {}), ({}, {k: a}):
        stock, patched, _ = gate_noise.denoise([gone, gone], extra)
        assert stock != patched
    stock, patched, _ = gate_noise.denoise([{"s/regs/addresses": 3}, {"s/regs/addresses": 3}], {"s/regs/addresses": 4})
    assert stock != patched


def test_every_module_the_gate_imports_for_a_run_is_in_the_key():
    """A fresh interpreter imports what runs a scenario: each module of this repository it loads must be hashed."""
    here = compare.HERE
    code = (f"import sys; sys.path.insert(0, {str(here)!r}); import compare, gate_run\n"
            "print(*[m.__file__ for m in list(sys.modules.values()) if getattr(m, '__file__', None)], sep=chr(10))")
    out = subprocess.run([sys.executable, "-I", "-B", "-c", code], capture_output=True, text=True, check=True).stdout
    loaded = {Path(f).resolve() for f in out.splitlines() if Path(f).resolve().is_relative_to(compare.ROOT)}
    imported = {compare.ROOT / n for n in gate_cache.IMPORTED}
    assert compare.ROOT / "compiler/flashfit.py" in loaded
    assert not {p for p in loaded if p.parent != here} - imported


def test_the_real_scenarios_name_their_files():
    """On the repository itself: the settings files that the scenarios load are part of their keys."""
    import gate_suite

    suite = {s["name"]: s for s in gate_suite.scenarios("full")}
    assert "emulator-rs/data/settings/dell-hdr-vivid.json" in gate_cache.references(suite["gate_settings_dell-hdr-vivid"])
    assert "emulator-rs/data/settings/dell-sdr-uniformity.json" in gate_cache.references(suite["dell_settings_profiles"])


def test_the_dump_counts_without_the_places_that_are_never_read(tree):
    """A scenario that names the dump: the key has the digest of the copy that prepare() made, not of the dump itself."""
    (tree / "dump.bin").write_text("the whole dump")
    (tree / "app.bin").write_text("the whole dump")
    assert gate_cache.sha(tree / "dump.bin") == gate_cache.sha(tree / "stock.bin")
    assert gate_cache.sha(tree / "dump.bin") != gate_cache.sha(tree / "app.bin")

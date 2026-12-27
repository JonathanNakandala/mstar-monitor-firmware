"""gate.py: coverage, noise and the verdict, without the emulator."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gate  # noqa: E402
import gate_noise  # noqa: E402
import gate_report  # noqa: E402
import gate_suite  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def no_dump(monkeypatch):
    """The list of never executed stock code needs the dump; test_gate_unrun.py tests it."""
    monkeypatch.setattr(gate_report.gate_unrun, "check", lambda edits: {"status": "ok", "ranges": []})


def side(obs, hits=None, errors=None):
    return {"obs": obs, "errors": errors or {}, "hits": hits}


def hit(insns=0, reads=0):
    return [{"insns": insns, "calls": min(insns, 1), "reads": reads, "bytes_read": reads, "reader": 0x300000 if reads else None}]


def report(stock, patched, hits, expect=None, control=False, info=None):
    args = SimpleNamespace(tier="quick", control=control)
    results = {"s": {"stock": side(stock), "patched": side(patched, hits)}}
    return gate_report.build("x", args, [{"name": "s"}], [(0x1000, 4)], [(0, b"", b"", "edits")], results, expect or {}, info or {}, {})


def test_equal_and_executed_passes():
    r = report({"s/a": 1}, {"s/a": 1}, hit(8))
    assert (r["result"], r["exit"], r["scenarios_reaching_patch"]) == ("no_difference", 0, 1)


def test_equal_but_never_executed_is_not_a_pass():
    r = report({"s/a": 1}, {"s/a": 1}, hit())
    assert (r["result"], r["exit"]) == ("not_covered", gate_report.NOT_COVERED)
    assert r["ranges_never_executed"]
    assert report({"s/a": 1}, {"s/a": 1}, hit(), control=True)["exit"] == 0


def test_differences_need_a_declaration():
    assert report({"s/a": 1}, {"s/a": 2}, hit(1))["exit"] == 1
    assert report({"s/a": 1}, {"s/a": 2}, hit(1), {"may_differ": ["s/*"]})["exit"] == 0
    assert report({"s/a": 1}, {"s/a": 1}, hit(1), {"differ": [{"key": "s/a"}]})["exit"] == 3


def test_failed_vector_check_fails():
    assert report({"s/a": 1}, {"s/a": 1}, hit(1), info={"patchkit_vectors": {"status": "FAIL"}})["exit"] == 1


def test_a_data_range_that_is_read_counts_and_says_so():
    r = report({"s/a": 1}, {"s/a": 1}, hit(reads=3))
    assert (r["result"], r["exit"], r["scenarios"][0]["executed"]) == ("no_difference", 0, "read")
    assert r["ranges_only_read"][0]["reads"] == 3 and not r["ranges_never_executed"]


def noisy(patched, *stock):
    return gate_noise.denoise(list(stock), patched)


def test_noise_drops_only_what_stock_itself_does_not_repeat():
    k = "s/end1:mmio/0xa0000000"
    a, b = {"writes": 5, "values": [1], "seq": "x"}, {"writes": 6, "values": [1], "seq": "y"}
    stock, patched, notes = noisy({k: {"writes": 9, "values": [1], "seq": "z"}}, {k: a}, {k: b})
    assert stock == patched == {k: {"values": [1]}} and notes["partly_judged"]
    stock, patched, _ = noisy({k: {"writes": 5, "values": [1, 2], "seq": "z"}}, {k: a}, {k: b})
    assert stock != patched  # a value no stock run wrote is still seen
    stock, patched, notes = noisy({k: a}, {k: a}, {})
    assert not stock and not patched and notes["not_judged"] == [k]


def test_noise_keeps_new_writes_missing_writes_and_strict_observations():
    k = "s/end1:mmio/0xa0000000"
    for stock_runs, patched in ((({}, {}), {k: {"writes": 1}}), (({k: {"writes": 1}},) * 2, {})):
        stock, out, _ = noisy(patched, *stock_runs)
        assert stock != out
    stock, out, notes = noisy({"s/end1:osd": "c"}, {"s/end1:osd": "a"}, {"s/end1:osd": "b"})
    assert stock != out and notes["strict_unstable_on_stock"] == ["s/end1:osd"]
    stock, out, notes = noisy({"s/end1:osd": "b"}, {"s/end1:osd": "a"}, {"s/end1:osd": "b"})
    assert stock == out and notes["strict_as_shifted_stock"] == ["s/end1:osd"]


def test_tiers_and_recipe_scenarios():
    full = {s["name"] for s in gate_suite.scenarios("full")}
    assert {s["name"] for s in gate_suite.scenarios("quick")} - {"gate_fald_quick"} <= full
    own = {"scenarios": [{"name": "menu", "kind": "serve", "file": "emulator-rs/data/scenarios/dell_nine_walk.jsonl"},
                         {"name": "fald", "kind": "python", "module": "scenarios/fald_step.py"}]}
    names = [s["name"] for s in gate.suite(own, "quick", None)]
    assert "dell_nine_walk" not in names and "gate_fald_quick" not in names and names[:2] == ["menu", "fald"]


def test_only_the_last_value_of_the_bridge_address_latch_is_not_judged():
    latch, data = "s/end1:mmio/0xa0007804", "s/end1:mmio/0xa0007800"
    a = {"writes": 8, "last": 133, "values": [133, 151], "seq": "x"}
    for key, equal in ((latch, True), (data, False)):
        stock, patched, _ = noisy({key: a | {"last": 151}}, {key: a}, {key: a})
        assert (stock == patched) is equal
    stock, patched, _ = noisy({latch: a | {"values": [133, 152]}}, {latch: a}, {latch: a})
    assert stock != patched  # an address stock never used is still a difference

"""The slot check on the built manager: it passes, with its one declared call into the code copy listed as accepted, and stops
passing when the declaration no longer fits. Files only. Needs your own dump, the tool copies of
`compiler/patchkit/patch.py --setup`, and cargo (it builds binlint)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "firmware/loader")]

import build_manager  # noqa: E402
import patch  # noqa: E402
from build_manager import lint_module  # noqa: E402


@pytest.fixture(scope="module")
def manager() -> bytes:
    try:
        return build_manager.build()
    except patch.PatchError as e:
        pytest.skip(str(e))


def declared_as(tmp_path, monkeypatch, change) -> None:
    """module_lint.json with the manager's declarations passed through `change`."""
    declared = json.loads(lint_module.DECLARATIONS.read_text())
    change(declared["manager-ab"])
    other = tmp_path / "module_lint.json"
    other.write_text(json.dumps(declared))
    monkeypatch.setattr(lint_module, "DECLARATIONS", other)


def not_passing(rep: dict) -> dict[str, str]:
    return {name: rule["status"] for name, rule in rep["rules"].items() if rule["status"] != "PASS"}


def test_the_manager_passes_and_lists_its_call_into_the_copy(manager):
    rep = lint_module.report(manager, "manager-ab")
    assert (rep["verdict"], not_passing(rep)) == ("PASS", {})
    assert len(rep["accepted"]) == 1 and "0x534000" in rep["accepted"][0]
    assert lint_module.check("manager-ab", manager) == manager


def test_it_writes_no_stock_ram():
    """Every write it declares is inside the memory that the loader reserved; the check fails on an undeclared one."""
    declared = json.loads(lint_module.DECLARATIONS.read_text())["manager-ab"]
    assert all(0x5324F0 <= int(w["addr"], 16) and int(w["addr"], 16) + w["len"] <= 0x5424F0 for w in declared["writes"])
    assert "indirect" not in declared


def test_ram_that_stock_saves_cannot_be_declared(manager, tmp_path, monkeypatch):
    """binlint's policy.json names it (ram.no_write): no declaration makes it writable."""
    declared_as(tmp_path, monkeypatch, lambda d: d["writes"].append({"addr": "0x4878a3", "len": 6, "why": "a test"}))
    rep = lint_module.report(manager, "manager-ab")
    assert not_passing(rep) == {"writes": "FAIL"}
    assert any("calibration record" in f for f in rep["rules"]["writes"]["findings"])


@pytest.mark.parametrize("change,rules", [
    (lambda d: d["body_call"].update(at="0x532622"), {"branches": "FAIL", "declared": "FAIL"}),  # the call moved
    (lambda d: d.pop("body_call"), {"branches": "FAIL"}),  # nothing vouches for the call
    (lambda d: (d.pop("body_call"), d.update(indirect=True)), {"flash": "NOT CHECKED"}),  # the general declaration
])
def test_it_is_refused_when_the_declaration_does_not_fit(manager, tmp_path, monkeypatch, change, rules):
    declared_as(tmp_path, monkeypatch, change)
    rep = lint_module.report(manager, "manager-ab")
    assert not_passing(rep) == rules and not rep["accepted"]
    with pytest.raises(lint_module.ModuleLintError):
        lint_module.check("manager-ab", manager)


@pytest.mark.parametrize("change", [
    lambda d: d["body_call"].update(body="0x534010"),  # not where the manager puts the code
    lambda d: d["body_call"].pop("why"),
    lambda d: d.update(indirect=True),
])
def test_a_declaration_that_cannot_be_used_is_an_error(manager, tmp_path, monkeypatch, change):
    declared_as(tmp_path, monkeypatch, change)
    with pytest.raises(lint_module.ModuleLintError, match="body_call"):
        lint_module.report(manager, "manager-ab")


def test_another_program_than_the_known_one_is_refused(manager, tmp_path, monkeypatch):
    other = tmp_path / "app.bin"
    data = bytearray(patch.stock_image().read_bytes())
    data[0x1000] ^= 1
    other.write_bytes(data)
    monkeypatch.setattr(lint_module.binlint, "STOCK", other)
    with pytest.raises(lint_module.ModuleLintError):
        lint_module.report(manager, "manager-ab")

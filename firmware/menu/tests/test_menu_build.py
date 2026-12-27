"""The builds of the Custom menu: the bytes are the known ones, the slot check passes them, and it catches each way a hook table or
a write can be wrong. Files only. Needs your own dump, the tool copies of `compiler/patchkit/patch.py --setup`, and cargo (it
builds binlint); skipped without them."""

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "firmware/menu")]

import build_custom  # noqa: E402
import patch  # noqa: E402
from build_custom import lint_module, slot  # noqa: E402
from fwtool.ladder import LINTED_BODIES, body_digest  # noqa: E402

PLAIN = "a9a28ed6e9ee73eef3fff516b7f3f8523b343682ff99ff058e66073d1b97bc6c"  # C1
LIVE = "3ddd7aab2a0e4a929003df7a40f72dca2c6ce49c2901573b0fd94f5e81a7112c"  # C4
TEXTS = (b"Live calibration >", b"LIVE CALIBRATION", b"Loads since change: ")


def built(variant: str) -> tuple[bytes, dict]:
    try:
        return build_custom.build(variant)
    except (patch.PatchError, FileNotFoundError) as e:
        pytest.skip(str(e))


@pytest.fixture(scope="module")
def plain() -> tuple[bytes, dict]:
    return built("plain")


@pytest.fixture(scope="module")
def live() -> tuple[bytes, dict]:
    return built("live")


def test_the_plain_menu_is_c1_and_has_no_live_calibration(plain):
    body, info = plain
    assert body_digest(body, info["entry"]) == PLAIN and PLAIN in LINTED_BODIES
    assert not any(text in body for text in TEXTS)


def test_the_live_menu_is_c4_and_has_no_interpreter(live):
    body, info = live
    assert body_digest(body, info["entry"]) == LIVE and LIVE in LINTED_BODIES
    assert all(text in body for text in TEXTS)
    assert b"out of fuel" not in body


def test_the_live_menu_adds_only_its_own_hooks(plain, live):
    of_plain, of_live = ({(h["address"], h["old"]) for h in info["hooks"]} for _, info in (plain, live))
    assert of_plain <= of_live
    assert len(of_live - of_plain) == sum(map(len, (build_custom.CAL_WRAPS, build_custom.CAL_CALLS, build_custom.LIVE_CALLS)))


def lint(body: bytes, info: dict, hooks: list | None = None, name: str = "custom-menu") -> dict:
    packed = slot.pack(body, 0, slot.SLOTS[0], 1, entry=info["entry"], interface=info["interface"])
    return lint_module.report(packed, name, info["hooks"] if hooks is None else hooks)


def failed(rep: dict) -> set[str]:
    return {name for name, rule in rep["rules"].items() if rule["status"] == "FAIL"}


@pytest.mark.parametrize("variant", ["plain", "live"])
def test_it_passes_the_slot_check_and_has_a_stack_bound(variant, request):
    rep = lint(*request.getfixturevalue(variant))
    assert (rep["verdict"], failed(rep)) == ("PASS", set())
    assert any(n.startswith("stack bound:") for n in rep["notes"])


def test_the_backlight_build_is_refused():
    assert "drive" in failed(lint(*built("backlight")))


def test_writes_must_be_declared(plain):
    assert failed(lint(*plain, name="not-in-module-lint")) >= {"writes"}


@pytest.mark.parametrize("change,rules", [
    ({"old": "00" * 6}, {"declared"}),  # not stock's bytes, and not the menu's own table
    ({"target": 0x20_0000}, {"branches", "intent"}),  # outside the menu, and not where the new bytes go
])
def test_a_wrong_hook_is_caught(plain, change, rules):
    body, info = plain
    hooks = copy.deepcopy(info["hooks"])
    hooks[0].update(change)
    assert failed(lint(body, info, hooks)) >= rules


def test_a_hook_inside_an_instruction_is_refused(plain):
    body, info = plain
    hooks = copy.deepcopy(info["hooks"])
    hooks[0]["address"] += 2
    with pytest.raises(lint_module.ModuleLintError, match="inside the stock instruction"):
        lint(body, info, hooks)


def test_a_table_that_differs_from_the_declared_hooks_is_caught(plain):
    body, info = plain
    assert "declared" in failed(lint(body, info, info["hooks"][:-1]))


def test_a_jump_inside_a_function_needs_its_declaration(plain, tmp_path, monkeypatch):
    declared = json.loads(lint_module.DECLARATIONS.read_text())
    assert declared["custom-menu"].pop("sites")
    without = tmp_path / "module_lint.json"
    without.write_text(json.dumps(declared))
    monkeypatch.setattr(lint_module, "DECLARATIONS", without)
    assert failed(lint(*plain)) >= {"declared", "intent"}

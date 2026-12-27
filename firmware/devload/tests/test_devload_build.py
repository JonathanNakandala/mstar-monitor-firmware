"""The normal builds of the custom menu hold no interpreter; only `--developer` does. Needs this project's compiler and
your own dump (skips without them)."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "firmware/menu"), str(ROOT / "compiler/patchkit"), str(ROOT)]
import build_custom  # noqa: E402
import patch  # noqa: E402

# Strings only the developer screen or title has.
TEXTS = (b"Developer mode >", b"DEVELOPER MODE", b"Hold SELECT 3 s: arm", b"out of fuel")




def built(variant: str):
    try:
        return build_custom.build(variant)
    except (patch.PatchError, FileNotFoundError) as error:
        pytest.skip(str(error))


def symbols(variant: str) -> set[str]:
    elves = sorted((build_custom.WORK / variant).glob("*.elf"))
    listing = patch.run([patch.tool("llvm-nm"), "--defined-only", *elves])
    return {line.split()[-1] for line in listing.splitlines() if len(line.split()) == 3}


def test_the_normal_build_has_no_receiver_and_no_interpreter():
    body, info = built("plain")
    names = symbols("plain")
    assert names and not {n for n in names if n.startswith(("dl_", "dev_")) or n == "dev"}
    assert not any(text in body for text in TEXTS)
    assert "dev" not in info["symbols"]


def test_the_live_build_receives_data_but_has_no_interpreter():
    body, _ = built("live")
    names = symbols("live")
    assert "dl_command" in names and not {"dl_vm_run", "dl_hook_run", "dl_host_peek"} & names
    assert b"out of fuel" not in body


def test_the_developer_build_has_them_and_fits_the_slot():
    body, _ = built("developer")
    assert {"dl_command", "dl_vm_run", "dev_tick", "dev_ddc", "dev"} <= symbols("developer")
    assert all(text in body for text in TEXTS)
    assert len(body) <= build_custom.slot.FEATURE_MAX


def test_both_hook_the_same_places_with_the_same_stock_bytes():
    places = [[(h["address"], h["group"], h["old"]) for h in built(v)[1]["hooks"]] for v in ("plain", "developer")]
    assert places[0] and places[0] == places[1]

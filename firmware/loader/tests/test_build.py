"""The loader and the manager built from source are the ones that `fwtool` writes, byte for byte. Files only. Needs your own
dump and the tool copies of `compiler/patchkit/patch.py --setup`; skipped without them."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "firmware/loader")]

import asm  # noqa: E402
import build_loader  # noqa: E402
import build_manager  # noqa: E402
import patch  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _tools():
    try:
        patch.read_dump()
        patch.tool("llvm-mc"), patch.tool("lld")
    except patch.PatchError as e:
        pytest.skip(str(e))


def test_the_loader_is_the_one_in_the_patch_file():
    patches, where = build_loader.build()
    assert patches == json.loads(build_loader.MANIFEST.read_text())["patches"]
    assert sum(len(p["replacement"]) // 2 for p in patches) == 1121
    assert where["entry"] == build_loader.ENTRY and where["patch"] == build_loader.PATCH_AT


def test_the_manager_is_the_one_that_fwtool_knows():
    packed = build_manager.build()
    assert build_manager.is_installed(packed)
    changed = bytearray(packed)
    changed[-1] ^= 1
    assert not build_manager.is_installed(bytes(changed))


def test_a_name_must_be_defined_above_its_first_use():
    below = '.section .text,"ax"\n bg.lwz r3,OFFSET(r4)\n.equ OFFSET, 8\n'
    with pytest.raises(patch.PatchError, match="OFFSET is used before it is defined"):
        asm.assemble("order", below)
    asm.check_order(".equ OFFSET, 8\n bg.lwz r3,OFFSET(r4)  # OFFSET\n")
    asm.check_order(" # OFFSET in a remark\n.equ OFFSET, 8\n")


def test_a_block_without_room_is_refused():
    found = {"entry": 4, "icache": 8, "patch": 8, "b_big": 253}
    with pytest.raises(patch.PatchError, match="no room for block b_big"):
        build_loader.pack(found)
    assert build_loader.pack(found | {"b_big": 252})["b_big"] == build_loader.GAPS[0][0]

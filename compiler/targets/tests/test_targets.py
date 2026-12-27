"""The target files: schema, one per board, unknown handling, inheritance, no hard-coded board constants."""

import json
import re
import shutil
import subprocess
import sys

import freestanding
import pytest
import target_loader
from linkgen import link_input
from schema_check import validate
from target_loader import HERE, UNKNOWN, TargetError, list_boards, load_layer, repo_root, resolve_target

PROFILES = repo_root() / "emulator-rs" / "data" / "boards"
# The profiles directory also holds "<board>.source.json" files and the "refused_spans*.json" tables. A board profile is exactly a file with schema "emu.board/1".
# generic-mstar is the emulator's opt-in guess profile for unknown firmware, not a monitor: it gets no target layer and
# the target loader refuses it (test_the_guess_profile_has_no_target).
NOT_A_BOARD = {"generic-mstar"}
PROFILE_IDS = sorted(
    p.stem
    for p in PROFILES.glob("*.json")
    if json.loads(p.read_text()).get("schema") == "emu.board/1" and p.stem not in NOT_A_BOARD
)
FACT_GROUPS = {"identify", "flash", "boot", "interrupt", "hooks", "dma", "fixed_reads", "devices", "registers", "builds"}
SCHEMA = json.loads((HERE / "schema" / "aeon_target.schema.json").read_text())


def test_one_target_file_per_profile():
    assert len(PROFILE_IDS) == 15
    assert list_boards() == PROFILE_IDS


@pytest.mark.parametrize("board", PROFILE_IDS)
def test_board_resolves_and_matches_profile(board):
    t = resolve_target(board, "aeon-r2")
    assert t.board_id == board and t.profile["id"] == board
    assert t.soc["id"] == t.profile["soc"].lower()
    assert len(t.profile_sha256) == 64
    assert t.tier_source["mode"] in ("own", "inherited", "none")


@pytest.mark.parametrize("board", PROFILE_IDS)
def test_overlay_repeats_no_profile_fact(board):
    overlay = json.loads((HERE / "boards" / f"{board}.json").read_text())
    assert not FACT_GROUPS & set(overlay)
    assert not {"name", "family", "monitor", "flash_size"} & set(overlay)


def test_the_guess_profile_has_no_target():
    for board in NOT_A_BOARD:
        assert json.loads((PROFILES / f"{board}.json").read_text())["monitor"] == "none"
        with pytest.raises(TargetError):
            resolve_target(board)


def test_fully_described_board_derives_values_from_profile():
    t = resolve_target("dell-up2718q")
    image = t.region("flash-image")
    assert image.size == t.profile["flash"]["size"]
    assert t.region("flash-xip").size == image.size
    assert t.region("feature").base is not UNKNOWN
    assert t.abi["link_register"] == "r9" and t.abi["frame_pointer"] is None
    assert t.inherited == {}


def _made_up_board(tmp_path, monkeypatch) -> str:
    """A board of which only the names are given, in copies of the target files and the profiles. No real board stays unknown for good."""
    for layer in target_loader.LAYER_DIRS.values():
        shutil.copytree(HERE / layer, tmp_path / "targets" / layer)
    profile = "emulator-rs/data/boards/made-up.json"
    _own_copy_of_the_profiles(tmp_path, monkeypatch, "generic-mstar", lambda p: None)
    (tmp_path / profile).write_text(json.dumps({"schema": "emu.board/1", "id": "made-up", "soc": "MST9U5"}))
    board = {"schema": "aeon.target.board/1", "id": "made-up", "profile": profile, "core": "aeon-r2", "soc": "mst9u5", "abi": None,
             "memory_map": {"status": "unknown"}, "link": {"status": "unknown"}}
    (tmp_path / "targets/boards/made-up.json").write_text(json.dumps(board))
    monkeypatch.setattr(target_loader, "HERE", tmp_path / "targets")
    return "made-up"


def test_unknown_is_unknown_not_a_default(tmp_path, monkeypatch):
    t = resolve_target(_made_up_board(tmp_path, monkeypatch))
    assert "no ABI is recorded" in freestanding.why_not(t)
    assert t.memory_map is UNKNOWN and t.abi is UNKNOWN and t.abi_id is UNKNOWN
    assert all(f["state"] is UNKNOWN for f in t.features.values())
    assert t.link == {"status": "unknown"}
    with pytest.raises(TargetError):
        link_input(t)
    d = resolve_target("dell-up2718q")
    assert d.features["mul_high_spr"]["state"] is UNKNOWN
    assert d.features["hard_mul"]["state"] == "present"
    assert d.region("stack").base is UNKNOWN and d.region("mmio").size is UNKNOWN


@pytest.mark.parametrize("board", ["lg-27gl850", "dell-s718ql"])
def test_a_known_convention_does_not_make_the_rest_known(board):
    t = resolve_target(board)
    assert t.abi_id == "aeon-r2-stock" and t.inherited == {} and "inherits" not in t.board
    assert t.memory_map is UNKNOWN and all(f["state"] is UNKNOWN for f in t.features.values())
    assert t.tier_source["mode"] == "none"


def test_inheritance_is_visible_and_capped():
    s = resolve_target("samsung-odyssey-g5")
    assert set(s.inherited) == {"memory_map", "link", "abi", "stock_link", "compiler_evidence"}
    assert s.tier_source["mode"] == "inherited" and s.tier_source["max_tier"] == "T1"
    assert any("inherited" in w for w in s.warnings())
    assert resolve_target("dell-up2718q").warnings() == []
    g = resolve_target("lg-27gl850")
    assert g.tier_source["max_tier"] == "T1" and g.tier_source["mode"] == "none"


def test_target_must_match_board_core():
    with pytest.raises(TargetError, match="does not match"):
        resolve_target("dell-up2718q", "mcs51")
    with pytest.raises(TargetError, match="no board"):
        resolve_target("not-a-board")


def test_schema_rejects_bad_layers():
    board = json.loads((HERE / "boards" / "dell-up2718q.json").read_text())
    ref = {"$ref": "#/$defs/board"}
    assert validate(board, ref, SCHEMA) == []
    assert validate({**board, "bogus": 1}, ref, SCHEMA)
    bad = json.loads(json.dumps(board))
    bad["memory_map"]["regions"][0]["base"] = "12345"
    assert any("base" in e for e in validate(bad, ref, SCHEMA))
    bad = json.loads(json.dumps(board))
    del bad["profile"]
    assert any("profile" in e for e in validate(bad, ref, SCHEMA))
    bad = json.loads(json.dumps(board))
    bad["confidence"]["evidence"] = "guess"
    assert validate(bad, ref, SCHEMA)


def test_soc_unknown_feature_never_absent_by_default():
    for soc in ("mst9u4", "mst9u5"):
        data = load_layer("soc", soc)
        core = load_layer("core", data["core"])
        assert set(data["features"]) == set(core["features"])


def test_example_link_input_is_current():
    t = resolve_target("dell-up2718q")
    stored = json.loads((HERE / "examples" / "dell-up2718q.link_input.json").read_text())
    assert stored == link_input(t)
    assert stored["load"]["address"] == "0x534000"


def test_bare_board_link_input_is_current():
    t = resolve_target("bare-aeon")
    stored = json.loads((HERE / "examples" / "bare-aeon.link_input.json").read_text())
    assert stored == link_input(t)
    # The bare board is linked where a Dell module is, with the harness ports in the register space.
    assert stored["load"] == {"region": "image", "address": "0x534000", "max_size": "0x2c0000"}
    assert set(t.inherited) == {"abi", "compiler_evidence"}
    harness = t.profile["harness"]
    assert t.region("harness-ports").base == int(harness["console_port"], 16)
    assert int(harness["exit_port"], 16) == int(harness["console_port"], 16) + 4
    assert int(harness["load"], 16) == t.region("image").base


def test_generated_files_are_current():
    assert freestanding.generate(check=True) == [], "run targets_cli.py --generate"
    assert sorted(p.name for p in freestanding.OUT.iterdir()) == ["aeon-r2-generic"]


def _own_copy_of_the_profiles(tmp_path, monkeypatch, name, change):
    """A repository root of its own whose profile `name` went through `change`; the board files stay the real ones."""
    boards = tmp_path / "emulator-rs/data/boards"
    boards.mkdir(parents=True)
    for p in PROFILES.glob("*.json"):
        (boards / p.name).write_text(p.read_text())
    profile = json.loads((boards / f"{name}.json").read_text())
    change(profile)
    (boards / f"{name}.json").write_text(json.dumps(profile))
    monkeypatch.setenv("AEON_REPO_ROOT", str(tmp_path))


def test_one_changed_number_reaches_every_file_and_the_check_sees_it(tmp_path, monkeypatch):
    before = freestanding.files(resolve_target("aeon-r2-generic"))
    assert "__stack_top = 0x00800000;" in before["link.ld"] and "AEON_STACK_TOP 0x00800000" in before["board.h"]
    _own_copy_of_the_profiles(tmp_path, monkeypatch, "aeon-r2-generic", lambda p: p["harness"].update(sp="0x700000"))
    after = freestanding.files(resolve_target("aeon-r2-generic"))
    assert "__stack_top = 0x00700000;" in after["link.ld"] and "__stack_bottom = 0x006f4000;" in after["link.ld"]
    assert "AEON_STACK_TOP 0x00700000" in after["board.h"] and "AEON_RAM_SIZE 0x00500000" in after["board.h"]
    assert freestanding.generate(check=True) == ["aeon-r2-generic/link.ld", "aeon-r2-generic/board.h"]


def test_ports_come_from_the_profile_the_generic_board_extends(tmp_path, monkeypatch):
    _own_copy_of_the_profiles(tmp_path, monkeypatch, "bare-aeon", lambda p: p["harness"].update(exit_port="0xa0ff0008"))
    assert "AEON_EXIT_PORT 0xa0ff0008" in freestanding.files(resolve_target("aeon-r2-generic"))["board.h"]


def test_a_program_that_would_reach_into_the_stack_is_refused(tmp_path, monkeypatch):
    _own_copy_of_the_profiles(tmp_path, monkeypatch, "aeon-r2-generic", lambda p: p["harness"].update(load="0x7f8000"))
    with pytest.raises(TargetError, match="must follow each other"):
        freestanding.files(resolve_target("aeon-r2-generic"))


def test_the_generic_profile_starts_where_programs_are_linked():
    p = resolve_target("aeon-r2-generic").profile
    assert p["boot"]["reset"] == p["harness"]["load"]


def test_only_boards_with_an_abi_and_a_free_standing_map_can_be_built_for():
    assert "no memory map" in freestanding.why_not(resolve_target("dell-s718ql"))
    assert "no memory map" in freestanding.why_not(resolve_target("bare-aeon"))
    assert freestanding.why_not(resolve_target("aeon-r2-generic")) is None


def test_no_board_constants_in_source():
    banned = re.compile(r"dell|up2718|samsung|odyssey|mst9u|aeon-r2|0x534000|0x203800|0xc0000000|gcc-4", re.I)
    for py in HERE.glob("*.py"):
        hits = [ln for ln in py.read_text().splitlines() if banned.search(ln)]
        assert not hits, f"{py.name}: {hits}"


def test_cli_requires_explicit_board_and_prints_flag():
    cli = str(HERE / "targets_cli.py")
    r = subprocess.run([sys.executable, cli], capture_output=True, text=True)
    assert r.returncode != 0 and "--board" in r.stderr
    r = subprocess.run([sys.executable, cli, "--target", "aeon-r2", "--board", "samsung-odyssey-g5"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "inherited" in r.stderr
    r = subprocess.run([sys.executable, cli, "--validate-all"], capture_output=True, text=True)
    assert r.returncode == 0 and "FAIL" not in r.stdout


def test_no_key_material_or_vendor_text_markers():
    for p in HERE.rglob("*.json"):
        text = p.read_text()
        assert not re.search(r"hdcp[_ ]?key|BEGIN [A-Z ]*KEY|secure[_-]r2[_ ]bytes", text, re.I), p.name


def test_spr_list_and_mmio_windows_are_data_with_evidence():
    """The core lists its SPRs (unique numbers, effect per direction); windows carry a tag and evidence, and a size
    that is not known is null with at most a scan limit, never a guess."""
    core = json.loads((HERE / "cores" / "aeon-r2.json").read_text())
    assert validate(core, SCHEMA) == []
    sprs = [s for g in core["registers"]["spr_groups"] for s in g["sprs"]]
    numbers = [int(s["number"], 16) for s in sprs]
    assert len(numbers) == len(set(numbers)) and {0x11, 0x20, 0x30, 0x40, 0x2808} <= set(numbers)
    assert all(s["read"] in ("pure", "side_effect", "unknown") and s["evidence"] for s in sprs)
    for layer in sorted((HERE / "socs").glob("*.json")) + sorted((HERE / "boards").glob("*.json")):
        doc = json.loads(layer.read_text())
        assert validate(doc, SCHEMA) == [], layer.name
        for w in doc.get("mmio_windows", []):
            assert w["evidence"] and w["tag"] in ("C", "I", "U"), (layer.name, w["id"])
            assert w["size"] is None or int(str(w["size"]), 0) > 0
    soc = json.loads((HERE / "socs" / "mst9u4.json").read_text())
    space = next(w for w in soc["mmio_windows"] if w["id"] == "register-space")
    assert space["size"] is None and space["upper_bound"] == "0xb0000000"

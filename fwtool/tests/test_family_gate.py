"""The monitor check. Samsung-shaped, HP-shaped and unknown images against the Dell fake chip are refused before
any chip command; the Dell flow is unchanged; a null chip refuses with the E0 instruction. Fake transports only."""

import json
import shutil
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from fwtool import flasher, identity, layout
from fwtool.fake import ChipProfile, FakeBridge
from fwtool.isp import IspFlash
from test_fwtool import BASE, RESOURCE

SCHEMA_FILE = identity.DATA.parent / "schemas" / "family.schema.json"


def engine_for(image: bytes = BASE, *, family: str | None = None, registry: identity.Registry | None = None,
               chip: ChipProfile | None = None):
    bridge = FakeBridge(image, chip=chip)
    config = flasher.Config(family=family) if family else None
    return bridge, flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), config, registry)


def samsung_shaped() -> bytes:
    """The Dell test image with its descriptor at 0x11000 and its table at 0x33080 (Samsung G5 offsets)."""
    image = bytearray(BASE)
    old_table = 0x32080
    table = bytes(image[old_table : old_table + 0x400])
    image[old_table : old_table + 0x400] = bytes(0x400)
    image[0x33080 : 0x33080 + len(table)] = table
    words = bytes(image[0x10000:0x10020])
    image[0x10000:0x10020] = bytes(0x20)
    image[0x11000:0x11020] = struct.pack("<I", 0x31080) + words[4:]
    return bytes(image)


def hp_shaped() -> bytes:
    """The Dell test image cut short, with a 256-byte signature filler and a 786-byte 'mstar'-XORed N/E block (filler digits)."""
    image = bytearray(BASE[:0x2D0000])
    image[0x20020:0x20024] = (len(image) - 4).to_bytes(4, "little")
    n = b"A5" * 256
    text = b"N = " + n + b"\r\nE = " + b"010001" + b"\0" * (786 - 4 - 512 - 6 - 6)
    block = bytes(b ^ b"mstar"[i % 5] for i, b in enumerate(text))
    return bytes(image) + b"\x5a" * 256 + block


def unknown_unsigned() -> bytes:
    image = bytearray(BASE)
    image[0x32080:0x32088] = bytes(8)  # no partition table magic
    image[0x10000:0x10020] = bytes(0x20)
    return bytes(image)


def untouched(bridge: FakeBridge) -> bool:
    return not (bridge.erased or bridge.programmed or bridge.resets)  # entering ISP is not an erase or a program


# -- the acceptance cases -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("make, word", [(samsung_shaped, "samsung-odyssey-g5"), (hp_shaped, "rsa2048-786"),
                                        (unknown_unsigned, "unknown family")])
def test_a_foreign_image_is_refused_before_any_chip_command(tmp_path, make, word):
    bridge, engine = engine_for()
    operations = bridge.operations
    with pytest.raises(flasher.Refused) as e:
        engine.apply(make(), BASE, tmp_path / "s")
    assert "monitor check" in str(e.value) and word in str(e.value)
    assert untouched(bridge) and bridge.operations == operations
    assert not (tmp_path / "s").exists()


def test_the_dell_flow_is_unchanged(tmp_path):
    bridge, engine = engine_for()
    assert engine.apply(RESOURCE, BASE, tmp_path / "s") > 0
    assert bytes(bridge.memory) == RESOURCE
    journal = json.loads((tmp_path / "s" / "journal.json").read_text())
    assert journal["chip"]["jedec"] == layout.JEDEC_ID.hex()


def test_a_foreign_target_over_a_dell_base_is_refused(tmp_path):
    bridge, engine = engine_for()
    with pytest.raises(flasher.Refused, match="monitor check"):
        engine.apply(hp_shaped(), BASE, tmp_path / "s")
    assert untouched(bridge)


def test_a_foreign_base_is_refused_too(tmp_path):
    bridge, engine = engine_for()
    with pytest.raises(flasher.Refused, match="monitor check.*base image"):
        engine.apply(RESOURCE, samsung_shaped(), tmp_path / "s")
    assert untouched(bridge)


# -- chip identity ------------------------------------------------------------------------------------------------------


def test_another_chip_id_is_refused_before_an_erase(tmp_path):
    bridge, engine = engine_for(chip=ChipProfile(jedec=bytes([0xEF, 0x40, 0x18])))
    with pytest.raises(flasher.Refused, match="monitor check.*unexpected flash id ef4018"):
        engine.apply(RESOURCE, BASE, tmp_path / "s")
    assert untouched(bridge)


def test_a_chip_id_naming_another_size_than_the_record_is_refused(tmp_path):
    chip = {"jedec": "c22019", "flash_bytes": 16777216, "source": "test"}
    policy_chip = {"jedec": "c22019", "size": 16777216}
    registry = variant(tmp_path, profile={"chip": chip}, policy={"chip": policy_chip})
    with pytest.raises(identity.IdentityRefused, match="monitor check.*names a 33554432 byte chip"):
        registry.check_chip("dell-up2718q", bytes.fromhex("c22019"), 0)


def test_a_busy_status_register_is_refused(tmp_path):
    bridge, engine = engine_for()
    bridge.status_register = 0x02
    with pytest.raises(flasher.Refused, match="monitor check.*status register"):
        engine.apply(RESOURCE, BASE, tmp_path / "s")
    assert untouched(bridge)


# -- data variants (copies in tmp) ---------------------------------------------------------------------------------------


def variant(tmp_path: Path, *, profile: dict | None = None, policy: dict | None = None) -> identity.Registry:
    profiles, policies = tmp_path / "profiles", tmp_path / "policy"
    shutil.copytree(identity.PROFILES_DIR, profiles)
    shutil.copytree(identity.POLICY_DIR, policies)
    for directory, name, change in ((profiles, "dell-up2718q.json", profile), (policies, "dell-up2718q.json", policy)):
        if change is not None:
            path = directory / name
            path.write_text(json.dumps({**json.loads(path.read_text()), **change}))
    return identity.Registry(profiles, policies)


def test_a_policy_with_a_null_chip_refuses_and_names_the_identity_read(tmp_path):
    bridge, engine = engine_for(registry=variant(tmp_path, policy={"chip": None}))
    with pytest.raises(flasher.Refused) as e:
        engine.apply(RESOURCE, BASE, tmp_path / "s")
    assert "monitor check" in str(e.value) and "read the chip first" in str(e.value) and "layout policy" in str(e.value)
    assert untouched(bridge)


def test_a_profile_with_a_null_chip_refuses_and_names_the_identity_read(tmp_path):
    chip = {"jedec": None, "flash_bytes": None, "source": "unknown [U]"}
    bridge, engine = engine_for(registry=variant(tmp_path, profile={"chip": chip}))
    with pytest.raises(flasher.Refused, match="monitor check.*read the chip first"):
        engine.apply(RESOURCE, BASE, tmp_path / "s")
    assert untouched(bridge)


def test_levels_allowed_l0_in_the_profile_or_the_policy_is_no_write_path(tmp_path):
    for where, kw in (("profile", {"profile": {"levels_allowed": ["L0"]}}), ("policy", {"policy": {"levels_allowed": ["L0"]}})):
        bridge, engine = engine_for(registry=variant(tmp_path / where, **kw))
        with pytest.raises(flasher.Refused, match="monitor check.*L0"):
            engine.apply(RESOURCE, BASE, tmp_path / where / "s")
        assert untouched(bridge)


def test_a_wrong_expected_descriptor_offset_refuses_the_dell_image(tmp_path):
    detect = {**identity.Registry().profiles["dell-up2718q"]["detect"], "descriptor_at": "0x11000"}
    bridge, engine = engine_for(registry=variant(tmp_path, profile={"detect": detect}))
    with pytest.raises(flasher.Refused, match="monitor check"):
        engine.apply(RESOURCE, BASE, tmp_path / "s")
    assert untouched(bridge)


def test_an_engine_loaded_with_another_policy_is_refused(tmp_path):
    other = {**layout.POLICY, "write_floor": "0x31000"}
    registry = identity.Registry()
    with pytest.raises(identity.IdentityRefused, match="monitor check.*another family"):
        registry.check_engine("dell-up2718q", other)


# -- every family but the Dell has no write path --------------------------------------------------------------------------


def test_only_the_dell_may_write_and_the_others_say_why(tmp_path):
    registry = identity.Registry()
    assert registry.effective_levels("dell-up2718q")[0] == "L0" and len(registry.effective_levels("dell-up2718q")) > 1
    for family in registry.profiles:
        if family == "dell-up2718q":
            registry.check_family(family)
            continue
        with pytest.raises(identity.IdentityRefused, match="monitor check"):
            registry.check_family(family)
        bridge, engine = engine_for(family=family)
        with pytest.raises(flasher.Refused, match="monitor check"):
            engine.apply(RESOURCE, BASE, tmp_path / family)
        assert untouched(bridge)


@pytest.mark.parametrize("changed", [False, True])
def test_an_up3218k_file_is_refused_whatever_checksums_fit(tmp_path, changed):
    """The Dell UP3218K has the UP2718Q's offsets. mstarfw packs its files again byte for byte and keeps their checksums right, for the
    emulator only: a file of its size (2,334,756 bytes) is refused here, with its own name and with the UP2718Q's."""
    base = BASE[:0x23A024]
    target = bytearray(base)
    target[-4:] = bytes(4) if not changed else b"\x12\x34\x56\x78"
    for family in (None, "dell-up3218k"):
        bridge, engine = engine_for(family=family)
        with pytest.raises(flasher.Refused, match="monitor check"):
            engine.apply(bytes(target), base, tmp_path / "s")
        assert untouched(bridge) and not (tmp_path / "s").exists()
    assert identity.Registry().effective_levels("dell-up3218k") == ["L0"]


def test_an_unknown_family_is_not_in_the_allowlist(tmp_path):
    bridge, engine = engine_for(family="no-such-family")
    with pytest.raises(flasher.Refused, match="monitor check.*not in the allowlist"):
        engine.apply(RESOURCE, BASE, tmp_path / "s")
    assert untouched(bridge)


def test_hp_is_read_only_with_no_bypass():
    with pytest.raises(identity.IdentityRefused) as e:
        identity.Registry().check_family("hp-u28")
    assert identity.READ_ONLY_NOTE in str(e.value)


def test_resume_and_restore_gate_the_session_images(tmp_path):
    bridge, engine = engine_for()
    engine.apply(RESOURCE, BASE, tmp_path / "s")
    _bridge, other = engine_for(family="samsung-odyssey-g5")
    for call in (other.resume, other.restore):
        with pytest.raises(flasher.Refused, match="monitor check"):
            call(tmp_path / "s")


# -- the profile files --------------------------------------------------------------------------------------------------


def _check(schema: dict, value, where: str) -> None:
    """The subset of JSON Schema the family schema uses (no jsonschema package here)."""
    if "const" in schema:
        assert value == schema["const"], where
    if "enum" in schema:
        assert value in schema["enum"], where
    kinds = schema.get("type")
    if kinds:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        python = {"string": str, "null": type(None), "integer": int, "object": dict, "array": list}
        assert any(isinstance(value, python[k]) and not (k == "integer" and isinstance(value, bool)) for k in kinds), where
    import re

    if isinstance(value, str):
        assert re.search(schema.get("pattern", ""), value), where
        assert len(value) >= schema.get("minLength", 0), where
    if isinstance(value, int) and "minimum" in schema:
        assert value >= schema["minimum"], where
    if isinstance(value, dict):
        for key in schema.get("required", ()):
            assert key in value, f"{where}: missing {key}"
        if schema.get("additionalProperties") is False:
            assert set(value) <= set(schema.get("properties", {})), f"{where}: extra keys {set(value) - set(schema['properties'])}"
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                _check(sub, value[key], f"{where}.{key}")
    if isinstance(value, list):
        assert len(value) >= schema.get("minItems", 0) and (not schema.get("uniqueItems") or len(set(value)) == len(value)), where
        for item in value:
            _check(schema.get("items", {}), item, where)
        if "contains" in schema:
            assert schema["contains"]["const"] in value, where


def test_every_profile_validates_against_the_family_schema():
    schema = json.loads(SCHEMA_FILE.read_text())
    assert schema["$id"] == identity.PROFILE_SCHEMA
    files = sorted(identity.PROFILES_DIR.glob("*.json"))
    assert len(files) >= 8
    for f in files:
        data = json.loads(f.read_text())
        _check(schema, data, f.name)
        assert data["id"] == f.stem


def test_the_schema_rejects_a_broken_profile():
    schema = json.loads(SCHEMA_FILE.read_text())
    good = json.loads((identity.PROFILES_DIR / "dell-up2718q.json").read_text())
    for broken in ({**good, "levels_allowed": ["L1"]}, {**good, "extra": 1}, {**good, "chip": {**good["chip"], "jedec": "XYZ"}},
                   {k: v for k, v in good.items() if k != "chip"}):
        with pytest.raises(AssertionError):
            _check(schema, broken, "broken")


def test_data_alone_never_opens_writing(tmp_path):
    """A complete profile and layout policy for another monitor, as good as the Dell's, are still refused: WRITABLE is code."""
    from mstarfw.image import flashplan

    registry = variant(tmp_path)
    for directory, name in ((registry.profiles_dir, "id"), (registry.policy_dir, "family")):
        data = json.loads((directory / "dell-up2718q.json").read_text())
        if name == "id":
            data["layout_policy"] = "copied-monitor.json"
            assert not flashplan.write_capable({**data, "id": "copied-monitor"}) and flashplan.write_capable(data)
        (directory / "copied-monitor.json").write_text(json.dumps({**data, name: "copied-monitor"}))
    registry = identity.Registry(registry.profiles_dir, registry.policy_dir)
    assert registry.effective_levels("copied-monitor") == registry.effective_levels("dell-up2718q")
    bridge, engine = engine_for(family="copied-monitor", registry=registry)
    operations = bridge.operations
    with pytest.raises(flasher.Refused, match="monitor check.*WRITABLE"):
        engine.apply(RESOURCE, BASE, tmp_path / "s")
    assert untouched(bridge) and bridge.operations == operations
    assert identity.WRITABLE == flashplan.WRITABLE == ("dell-up2718q",)

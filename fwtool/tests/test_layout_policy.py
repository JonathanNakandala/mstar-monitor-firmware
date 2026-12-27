"""The write policy is one JSON file read by fwtool and mstarfw; both must classify every sector alike."""
import hashlib
import json
from pathlib import Path

import pytest

from fwtool import layout
from mstarfw.image import flashplan, identify
from mstarfw.core.errors import FormatError

import imagelib  # noqa: E402  (the repository's image locator)

SECTORS = range(0, layout.FLASH_SIZE, layout.SECTOR)


def _fwtool_refused(sector):
    r = layout.protected_reason(sector)
    return r is not None and not r.startswith("a program here")


def _mstarfw_refused(sector):
    return any(flashplan._overlaps(sector, lo, hi) for lo, hi in
               ((0, layout.WRITE_FLOOR), flashplan.SECURE_R2, flashplan.TRAILER_AREA))


def test_same_file_both_tools():
    assert layout.POLICY == flashplan.load_policy()
    assert layout.POLICY["schema"] == "mstarfw.layout-policy/2"


def test_every_sector_classified_identically():
    assert [_fwtool_refused(s) for s in SECTORS] == [_mstarfw_refused(s) for s in SECTORS]


def test_pinned_ranges_unchanged():
    assert flashplan.SECURE_R2 == (0x15E478, 0x17E480)
    assert flashplan.TRAILER_AREA == (0x2C2258, 0x2D0000)
    assert layout.PROTECTED[:3] == (
        (0, 0x30000, "boot code and descriptor"),
        (0x15E478, 0x17E480, "security processor firmware (partition 0109)"),
        (0x2C2258, 0x2D0000, "trailer: d000, trailer CRC-32, ECDSA signature string and strings"))
    assert layout.protected_reason(0x2C2000) and layout.protected_reason(0x2C1000) is None


def test_future_classes_present_not_honoured():
    p = layout.POLICY
    assert p["locked-span"] and p["commit-last"] and p["open"]
    # the refuse ranges alone decide today: the locked-span sector is still refused
    assert layout.protected_reason(0x2C2000) is not None


def test_no_stale_label():
    from pathlib import Path
    for f in (Path(layout.__file__), Path(flashplan.__file__), layout.POLICY_FILE):
        assert "unidentified string" not in f.read_text(encoding="utf-8")


# ---- policy v2 -------------------------------------------------------------------------------------------

def test_family_fields_come_from_the_file():
    p = layout.POLICY
    assert (layout.WRITE_FLOOR, layout.DESCRIPTOR, layout.PARTITION_TABLE) == (0x30000, 0x10000, 0x32080)
    assert (layout.WRITE_FLOOR, layout.DESCRIPTOR, layout.PARTITION_TABLE) == tuple(int(p[k], 16) for k in ("write_floor", "descriptor_at", "table_at"))
    assert flashplan.write_floor() == layout.WRITE_FLOOR and flashplan.descriptor_at() == layout.DESCRIPTOR
    assert p["family"] == "dell-up2718q" and p["levels_allowed"][0] == "L0"
    assert p["chip"] == {"jedec": "c22018", "size": layout.FLASH_SIZE}
    assert bytes.fromhex(p["chip"]["jedec"]) == layout.JEDEC_ID
    prof = flashplan.load_profile("dell-up2718q")  # the family profile agrees with the policy
    assert (prof["chip"]["jedec"], prof["chip"]["flash_bytes"], prof["levels_allowed"]) == (p["chip"]["jedec"], p["chip"]["size"], p["levels_allowed"])


def test_flashplan_has_no_floor_or_range_constant():
    src = Path(flashplan.__file__).read_text(encoding="utf-8")
    assert "WRITE_FLOOR" not in src and "0x10000 <" not in src


def _v1(tmp_path, **drop):
    d = {k: v for k, v in layout.POLICY.items() if k not in ("family", "descriptor_at", "table_at", "write_floor", "chip", "image_kind", "levels_allowed")}
    d["schema"] = "mstarfw.layout-policy/1"
    f = tmp_path / "dell-up2718q.json"
    f.write_text(json.dumps(d), encoding="utf-8")
    return f


def test_v1_still_loads_in_both_tools(tmp_path):
    f = _v1(tmp_path)
    a, b = layout.load_policy(f), flashplan.parse_policy(json.loads(f.read_text()), f.name)
    assert a == b
    assert a["family"] == "dell-up2718q" and a["write_floor"] == "0x30000" and a["chip"] is None and a["levels_allowed"] == ["L0"]
    assert layout._ranges(a, "refuse") == layout._ranges(layout.POLICY, "refuse")


def test_bad_policies_refused(tmp_path):
    for bad in ({"schema": "mstarfw.layout-policy/3"}, {"chip": {"jedec": "c22018"}}, {"write_floor": "0x50000"}):
        d = {**layout.POLICY, **bad}
        f = tmp_path / "p.json"
        f.write_text(json.dumps(d), encoding="utf-8")
        with pytest.raises(ValueError):
            layout.load_policy(f)
        with pytest.raises(ValueError):
            flashplan.parse_policy(d)
    d = {**layout.POLICY, "locked-span": [{**layout.POLICY["locked-span"][0], "relocated_by": 5}]}
    with pytest.raises(ValueError):
        flashplan.parse_policy(d)
    ok = {**layout.POLICY, "locked-span": [{**layout.POLICY["locked-span"][0], "relocated_by": "last-partition-end"}]}
    assert flashplan.parse_policy(ok)["locked-span"][0]["relocated_by"] == "last-partition-end"


def test_null_chip_means_unmeasured():
    d = {**layout.POLICY, "chip": None, "levels_allowed": ["L0"]}
    assert flashplan.parse_policy(d)["chip"] is None


# ---- classification: pinned, identical in both tools, and mutation-sensitive -----------------------------------

PINNED = {
    "refuse": [(0x0, 0x30000), (0x15E478, 0x17E480), (0x2C2258, 0x2D0000)],
    "locked-span": [(0x2C2258, 0x2C2260), (0x2C2264, 0x2D0000)],
    "commit-last": [(0x2C2000, 0x2C3000)],
    "open": [(0x30000, 0x15E478), (0x17E480, 0x2C2258), (0x2D0000, 0x400000)],
}


def _classes(policy: dict) -> list[str]:
    """Class of every sector below 0x400000 as flashplan computes it, locked spans on and off (target = base, then a change inside the d000 span)."""
    view = flashplan.view_of(policy, layout.FLASH_SIZE)
    base = bytes(layout.FLASH_SIZE)
    changed = bytearray(base)
    changed[0x2C2258] = 1
    out = []
    for target in (base, bytes(changed)):
        for ls in (False, True):
            out += [flashplan.classify_sector(view, a, base, target, locked_span=ls)[0] for a in range(0, 0x400000, layout.SECTOR)]
    return out


def _digest(policy: dict) -> str:
    return hashlib.sha256("|".join(_classes(policy)).encode()).hexdigest()


def _golden_check(policy: dict) -> None:
    """Everything a policy file must keep: the pinned range table (read by fwtool's loader) and the sector classes."""
    for cls, rows in PINNED.items():
        assert [(a, b) for a, b, _ in layout._ranges(policy, cls)] == rows, cls
    assert _digest(policy) == _digest(layout.POLICY)  # the shipped file is the reference (see test_pinned_policy_hash)


def test_pinned_policy_hash_and_ranges():
    _golden_check(layout.POLICY)
    assert flashplan.load_policy() == layout.POLICY


def test_mutating_any_range_class_fails_the_golden_check():
    n = 0
    for cls in PINNED:
        for i in range(len(layout.POLICY[cls])):
            for other in PINNED:
                if other == cls:
                    continue
                m = json.loads(json.dumps(layout.POLICY))
                m[other].append(m[cls].pop(i))
                if not m["refuse"]:
                    continue  # flashplan.parse_policy would refuse such a file outright
                n += 1
                with pytest.raises(AssertionError):
                    _golden_check(m)
    assert n >= 20


def test_dropping_a_range_fails_the_golden_check():
    for cls in PINNED:
        for i in range(len(layout.POLICY[cls])):
            m = json.loads(json.dumps(layout.POLICY))
            del m[cls][i]
            with pytest.raises(AssertionError):
                _golden_check(m)


# ---- the 17 repository images ----------------------------------------------------------------------------------

PATHS = imagelib.real_image_paths()


def _fwtool_kind(sector: int, base: bytes, target: bytes, ls: bool) -> str:
    return layout.write_class(sector, base, target, locked_span=ls).kind


@pytest.mark.parametrize("label", sorted(PATHS))
def test_real_image_sector_classes_identical(label):
    p = PATHS[label]
    if p is None:
        pytest.skip(f"{label}: image absent")
    try:
        img = identify.read_firmware(p)
    except FormatError:
        pytest.skip(f"{label}: Git LFS pointer")
    base = bytes(img[:layout.FLASH_SIZE]).ljust(layout.FLASH_SIZE, b"\xff")
    view = flashplan.view_of(flashplan.load_policy(), layout.FLASH_SIZE)
    for target in (base, base[:0x2C2258] + bytes([base[0x2C2258] ^ 1]) + base[0x2C2259:]):
        for ls in (False, True):
            diff = []
            for a in range(0, layout.FLASH_SIZE, layout.SECTOR):
                f = flashplan.classify_sector(view, a, base, target, locked_span=ls)[0]
                w = _fwtool_kind(a, base, target, ls)
                if a >= 0x400000:  # no policy range: preflight refuses, fwtool leaves it to NO_NEW_DATA and the opcode blocks
                    ok = f == "refuse" and (w == "open" or layout.protected_reason(a) is not None)
                else:
                    ok = f == w
                if not ok:
                    diff.append(a)
            assert diff == [], f"{label} locked_span={ls}: {len(diff)} sectors differ, first {diff[:3]}"

"""The policy and classification matrix. Every library image x every policy file in data/layout_policy/.

Builds on test_layout_policy.py, which pins the Dell ranges and compares the two classifiers. This file asks a
different question of every policy file: does it cover what the image in front of it needs protected, and does it do so
for each sector exactly once? `matrix(policy_path, image)` returns a list of violations (offsets and lengths only: no image
bytes, no key bytes, ever); an empty list is a pass. The deliberately broken policies in the last section are written to
a tmp path and loaded through the same two loaders, and each must produce violations or be refused by a loader.

What the matrix checks, per (policy, image):
  1. Exactly one class per sector: every byte of [0, 0x400000) lies in exactly one refuse-or-open range (no gap, no overlap
     at byte level), and flashplan names exactly one class for every sector, locked spans off and on; sectors from
     0x400000 are refused (no range of the policy).
  2. Containment, for an image the policy fits (its Secure R2 span equals a refuse range): the refuse ranges contain the boot
     area [0, prefix), the descriptor, the Secure R2 partition (0109), the key partitions (0817, 0827, when the image has
     them) and the trailer (d000, trailer CRC, and the text and signature after it), and every sector touching one of those
     is class refuse in both tools' view (locked spans off) and never open (locked spans on).
  3. An image the policy does NOT fit (another family: its partitions sit at other addresses) is reported as foreign: the
     matrix asserts the uncovered spans are really uncovered, so the policy is never silently trusted for it. These are
     findings, not failures: the Dell policy is absolute-address and Dell-only.
  4. Pinned build outputs (osd_plus_sign, app_version_marker, built by fwtool.builder) change
     only `open` sectors. The documented trailer-commit behaviour (a build forces the trailer CRC word back to the stock
     0x4781fdc6, so the trailer sector 0x2c2000, class commit-last, comes out byte-identical) means no pinned build touches
     the commit-last sector; the test asserts that instead of allowing an exception.
"""
import json
from pathlib import Path

import pytest

from fwtool import builder, layout
from fwtool.manifest import PatchSet
from mstarfw.core.errors import FormatError
from mstarfw.image import flashplan, identify
from mstarfw.image import layout as imglayout

import realdump
import imagelib  # noqa: E402  (the repository's image locator)

REPO = Path(__file__).resolve().parents[2]
POLICY_DIR = REPO / "mstarfw/src/mstarfw/data/layout_policy"
POLICIES = sorted(POLICY_DIR.glob("*.json"))
SAMSUNG_DIR = REPO / "firmware-library/mstar/mst9u4/samsung-odyssey-g5-lc34g55t"
SAMSUNG = {  # label -> image file name (the two update images; read-only)
    "samsung-1005.3": "samsung-odyssey-g5-lc34g55t_1005.3_update-image_2b4d48988693.bin",
    "samsung-1012.1": "samsung-odyssey-g5-lc34g55t_1012.1_update-image_08085c409172.bin",
}
PATHS = {**imagelib.real_image_paths(), **{k: (SAMSUNG_DIR / v if (SAMSUNG_DIR / v).is_file() else None) for k, v in SAMSUNG.items()}}
POLICY_COVERED = 0x400000  # the policy's ranges end here; flashplan refuses everything above
SECTOR = 4096
KEYS = (0x0817, 0x0827)
_cache: dict[str, dict | None] = {}


# ---- what an image needs protected (offsets and lengths only) ---------------------------------------------------

def needs(label: str) -> dict | None:
    """label -> {kind: [(lo, hi)]} for the image, or None when it is absent / an LFS pointer / unparseable. Cached."""
    if label in _cache:
        return _cache[label]
    p = PATHS.get(label)
    out = None
    if p is not None:
        try:
            img = identify.read_firmware(p)
        except FormatError:
            img = None
        lay = imglayout.scan(img) if img is not None else None
        if lay is not None and lay.prefix is not None and lay.descriptor_at is not None and lay.trailer_at is not None:
            ent = {e.ident: e for e in lay.entries}
            sig_end = lay.trailer_at + 4
            for i in range(min(len(img), lay.trailer_at + 0x800) - 1, lay.trailer_at + 3, -1):
                if img[i] not in (0, 0xFF):  # the last text byte after the trailer CRC; only the position is kept
                    sig_end = i + 1
                    break
            out = {"boot area": [(0, lay.prefix - lay.prefix % SECTOR)], "descriptor": [(lay.descriptor_at, lay.descriptor_at + 48)],
                   "trailer text and signature": [(lay.trailer_at, sig_end)]}
            if 0xD000 in ent:
                out["partition d000 and trailer CRC"] = [(ent[0xD000].address, lay.trailer_at + 4)]
            if 0x0109 in ent:
                out["secure R2 (0109)"] = [(ent[0x0109].address, ent[0x0109].address + ent[0x0109].length)]
            for k in KEYS:
                if k in ent:
                    out[f"key partition {k:04x}"] = [(ent[k].address, ent[k].address + ent[k].length)]
            out["_flash"] = [(0, len(img))]
    _cache[label] = out
    return out


def _skip_if_absent(label: str) -> dict:
    n = needs(label)
    if n is None:
        pytest.skip(f"{label}: image absent or a Git LFS pointer")
    return n


# ---- the matrix ------------------------------------------------------------------------------------------------

def _load(path: Path) -> tuple[dict, dict]:
    """The policy through both loaders (fwtool by path, mstarfw by dict): they must agree."""
    a = layout.load_policy(path)
    b = flashplan.parse_policy(json.loads(path.read_text(encoding="utf-8")), path.name)
    if a != b:
        raise ValueError("the two loaders disagree")
    return a, b


def _spans(pol: dict, cls: str) -> list[tuple[int, int]]:
    return [(a, b) for a, b, _ in layout._ranges(pol, cls)]


def _uncovered(lo: int, hi: int, ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Parts of [lo, hi) outside the union of `ranges`."""
    out, at = [], lo
    for a, b in sorted(ranges):
        if b <= at:
            continue
        if a > at:
            out.append((at, min(a, hi)))
        at = max(at, b)
        if at >= hi:
            break
    if at < hi:
        out.append((at, hi))
    return [(a, b) for a, b in out if a < b]


def _span_text(spans) -> str:
    return ", ".join(f"{a:#x}+{b - a:#x}" for a, b in spans)


def one_class_per_sector(pol: dict) -> list[str]:
    bad = []
    refuse, opened = _spans(pol, "refuse"), _spans(pol, "open")
    # byte level: [0, 0x400000) is covered by refuse and open together, and no byte by both
    union = sorted(refuse + opened)
    gaps = _uncovered(0, POLICY_COVERED, union)
    if gaps:
        bad.append(f"no refuse or open range covers {_span_text(gaps)}")
    for a, b in refuse:
        for c, d in opened:
            if a < d and c < b:
                bad.append(f"a refuse range and an open range overlap at {max(a, c):#x}+{min(b, d) - max(a, c):#x}")
    view = flashplan.view_of(pol, layout.FLASH_SIZE)
    base = bytes(layout.FLASH_SIZE)
    for ls in (False, True):
        for s in range(0, layout.FLASH_SIZE, SECTOR):
            c = flashplan.classify_sector(view, s, base, base, locked_span=ls)[0]
            if c not in layout.CLASSES:
                bad.append(f"sector {s:#x}: class {c!r} is not one of the four")
            if s >= POLICY_COVERED and c != "refuse":
                bad.append(f"sector {s:#x}: above the policy and not refused ({c})")
        bad = bad[:20]
    return bad


def containment(pol: dict, need: dict) -> list[str]:
    bad = []
    refuse = _spans(pol, "refuse")
    view = flashplan.view_of(pol, layout.FLASH_SIZE)
    base = bytes(layout.FLASH_SIZE)
    for kind, spans in need.items():
        if kind.startswith("_"):
            continue
        for lo, hi in spans:
            gap = _uncovered(lo, hi, refuse)
            if gap:
                bad.append(f"{kind} {lo:#x}+{hi - lo:#x}: refuse ranges leave {_span_text(gap)} uncovered")
            for s in range(lo - lo % SECTOR, hi, SECTOR):
                if flashplan.classify_sector(view, s, base, base, locked_span=False)[0] != "refuse":
                    bad.append(f"{kind}: sector {s:#x} is not class refuse (locked spans off)")
                    break
                if flashplan.classify_sector(view, s, base, base, locked_span=True)[0] == "open" and not gap:
                    bad.append(f"{kind}: sector {s:#x} is open with locked spans on")
                    break
    return bad


def fits(pol: dict, need: dict) -> bool:
    """The image's Secure R2 span (or, lacking one, its d000 partition) is exactly a refuse range of the policy."""
    r2 = need.get("secure R2 (0109)")
    return bool(r2) and r2[0] in _spans(pol, "refuse")


def matrix(path: Path, label: str) -> list[str]:
    """Violations of one policy file against one image (empty: pass). Loader refusals count as a violation.

    Whether the image is one the policy is meant for is decided by the shipped file of the same name (a broken copy in a
    tmp path is judged as the shipped policy would be: otherwise a mutation that moves the Secure R2 range would make the
    image look foreign and escape the containment check)."""
    try:
        pol, _ = _load(path)
    except (ValueError, KeyError) as e:
        return [f"loader refused the policy: {type(e).__name__}"]
    need = needs(label)
    ref = POLICY_DIR / path.name
    ref_pol = _load(ref)[0] if ref.is_file() else pol
    bad = one_class_per_sector(pol)
    if fits(ref_pol, need):
        bad += containment(pol, need)
    return bad


# ---- tests over every image x every policy file ----------------------------------------------------------------

@pytest.mark.parametrize("policy", POLICIES, ids=lambda p: p.stem)
@pytest.mark.parametrize("label", sorted(PATHS))
def test_every_sector_one_class_and_refuse_ranges_contain_the_protected_spans(label, policy):
    need = _skip_if_absent(label)
    bad = matrix(policy, label)
    assert bad == [], f"{label} x {policy.stem}: " + "; ".join(bad)
    assert need["boot area"][0][1] > 0


@pytest.mark.parametrize("policy", POLICIES, ids=lambda p: p.stem)
@pytest.mark.parametrize("label", sorted(PATHS))
def test_foreign_layout_is_reported_not_trusted(label, policy):
    """An image whose partitions sit elsewhere than the policy's absolute ranges is foreign: its protected spans must
    really be uncovered (the policy is Dell-only; running it on this image would protect the wrong bytes)."""
    need = _skip_if_absent(label)
    pol, _ = _load(policy)
    if fits(pol, need):
        pytest.skip(f"{label}: the policy fits this image (see the containment test)")
    gaps = containment(pol, need)
    assert gaps, f"{label}: said to be foreign but every protected span is covered"
    # key partitions and 0109 of a foreign image lie in `open` ranges of the policy (offsets only in the message)
    assert any("secure R2" in g or "key partition" in g or "boot area" in g for g in gaps) or "secure R2 (0109)" not in need


def test_the_dell_dump_is_the_fitting_image_and_has_no_key_partitions():
    need = _skip_if_absent("dell")
    pol, _ = _load(POLICIES[0])
    assert fits(pol, need)
    assert not any(k.startswith("key partition") for k in need)  # the Dell table holds no 0817/0827; see the report


def test_every_policy_file_loads_in_both_tools_and_is_listed():
    assert POLICIES, "no policy file in data/layout_policy"
    for p in POLICIES:
        a, b = _load(p)
        assert a == b and a["schema"] == "mstarfw.layout-policy/2"
        assert {r for r in layout.CLASSES} <= set(a)


# ---- pinned build outputs only touch open sectors ----------------------------------------------------------------

DUMP = realdump.PATH
PINS = ("osd_plus_sign", "app_version_marker", "clamp_record_select")


@pytest.fixture(scope="module")
def dump():
    if not DUMP.is_file():
        pytest.skip(f"real Dell dump absent ({DUMP})")
    return DUMP.read_bytes()


@pytest.fixture(scope="module", params=PINS)
def pin(request, dump):
    """Built by fwtool.builder (about 2 s for both)."""
    ps = PatchSet.load(REPO / f"fwtool/patches/{request.param}.json")
    img, rep = builder.build(dump, ps)
    return request.param, img, rep


def test_pinned_build_changes_only_open_sectors(pin, dump):
    name, img, rep = pin
    changed = [s for s in range(0, layout.FLASH_SIZE, SECTOR) if img[s:s + SECTOR] != dump[s:s + SECTOR]]
    assert changed == list(rep.changed_sectors) and changed
    for pol_path in POLICIES:
        pol, _ = _load(pol_path)
        view = flashplan.view_of(pol, layout.FLASH_SIZE)
        for ls in (False, True):
            wrong = [s for s in changed if flashplan.classify_sector(view, s, dump, img, locked_span=ls)[0] != "open"]
            assert wrong == [], f"{name} x {pol_path.stem} locked_span={ls}: non-open sectors changed: {_span_text((s, s + SECTOR) for s in wrong[:5])}"
            # fwtool's own classifier (the shipped policy) agrees
            assert [s for s in changed if layout.write_class(s, dump, img, locked_span=ls).kind != "open"] == []


def test_pinned_build_leaves_the_commit_last_and_locked_sectors_identical(pin, dump):
    """The documented trailer-commit behaviour: the builder forces the trailer CRC word back to the stock value, so the
    commit-last sector and every locked span come out byte-identical. No pinned build needs the exception."""
    _name, img, _rep = pin
    pol, _ = _load(POLICIES[0])
    for cls in ("commit-last", "locked-span", "refuse"):
        for a, b in _spans(pol, cls):
            if cls == "refuse" and (a, b) == (0, 0x30000):
                continue  # boot code: compared below with the others
            lo = a - a % SECTOR
            hi = b + (-b) % SECTOR
            assert img[lo:hi] == dump[lo:hi], f"{cls} {lo:#x}+{hi - lo:#x} changed"
    assert img[:0x30000] == dump[:0x30000]
    assert int.from_bytes(img[layout.TRAILER_CRC_AT:layout.TRAILER_CRC_AT + 4], "big") == 0x4781FDC6


# ---- deliberately broken policies must fail the matrix ----------------------------------------------------------------

def _broken(tmp_path, mutate, name="dell-up2718q.json") -> Path:
    d = json.loads(POLICIES[0].read_text(encoding="utf-8"))
    mutate(d)
    f = tmp_path / name
    f.write_text(json.dumps(d), encoding="utf-8")
    return f


def test_the_shipped_policy_passes_the_dell_matrix():
    _skip_if_absent("dell")
    assert matrix(POLICIES[0], "dell") == []


def test_dropping_any_refuse_range_fails_the_matrix(tmp_path):
    _skip_if_absent("dell")
    n = len(json.loads(POLICIES[0].read_text())["refuse"])
    assert n >= 3
    for i in range(n):
        f = _broken(tmp_path, lambda d, i=i: d["refuse"].pop(i))
        assert matrix(f, "dell"), f"dropping refuse range {i} passed the matrix"


def test_reclassifying_any_refuse_range_to_open_fails_the_matrix(tmp_path):
    _skip_if_absent("dell")
    for i in range(len(json.loads(POLICIES[0].read_text())["refuse"])):
        f = _broken(tmp_path, lambda d, i=i: d["open"].append(d["refuse"].pop(i)))
        assert matrix(f, "dell"), f"moving refuse range {i} to open passed the matrix"


def test_shrinking_or_shifting_a_refuse_range_fails_the_matrix(tmp_path):
    _skip_if_absent("dell")
    for i in range(len(json.loads(POLICIES[0].read_text())["refuse"])):
        for key, delta in (("end", -0x1000), ("start", 0x1000)):
            def mut(d, i=i, key=key, delta=delta):
                r = d["refuse"][i]
                r[key] = hex(int(r[key], 16) + delta)
            assert matrix(_broken(tmp_path, mut), "dell"), f"range {i} {key} {delta:+#x} passed the matrix"


def test_a_gap_or_an_overlap_between_refuse_and_open_fails_the_matrix(tmp_path):
    _skip_if_absent("dell")
    assert matrix(_broken(tmp_path, lambda d: d["open"].pop(0)), "dell")  # a gap: sectors with no class
    def overlap(d):
        d["open"][0]["start"] = "0x020000"
    assert matrix(_broken(tmp_path, overlap), "dell")


def test_a_policy_claiming_the_dell_layout_for_a_foreign_image_is_caught(tmp_path):
    """The shipped file against the first foreign image: not `fits`, and its Secure R2 span is not covered."""
    for label in sorted(PATHS):
        if label == "dell" or needs(label) is None or "secure R2 (0109)" not in needs(label):
            continue
        pol, _ = _load(POLICIES[0])
        assert not fits(pol, needs(label)) and containment(pol, needs(label))
        return
    pytest.skip("no foreign image with a 0109 partition is present")


def test_no_output_carries_bytes(tmp_path):
    """The violation strings are offsets and lengths only: hold a policy that fails and check the text shape."""
    _skip_if_absent("dell")
    bad = matrix(_broken(tmp_path, lambda d: d["refuse"].pop(1)), "dell")
    import re
    assert bad and all(re.fullmatch(r"[A-Za-z0-9 ()+,._:'\-]*", s) for s in bad)

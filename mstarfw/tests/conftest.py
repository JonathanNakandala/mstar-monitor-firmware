"""Fixtures. Real-firmware tests are skipped when the file is absent (marker needs_dump)."""

import hashlib
from pathlib import Path

import pytest

from imagelib import DELL, GP27U, KTC, LG, REPO, real_image_paths  # noqa: F401  (tests/ is on pythonpath)

SYNTHETIC_DANGEROUS = (5900, 5964)  # application offsets of synthetic.build_image that no test edits
SYNTHETIC_SHIFT = 30  # test_anchor's shifted build: filler inserted before the range
SYNTHETIC_0109 = 0x20008  # length of the synthetic images' first partition
SYNTHETIC_END = 0x100000  # and it starts below this; a real Dell layout has one of that length far above


def _synthetic_family():
    """The test record of the synthetic images: one hashed dangerous range of their application."""
    from mstarfw import protected, synthetic

    lo, hi = SYNTHETIC_DANGEROUS
    digest = hashlib.sha256(synthetic._compressible(6000, 9)[lo:hi]).hexdigest()[:16]
    images = tuple(protected.ImageEntry("synthetic", None, 0x30080, 0x32080, (protected.Range(
        "synthetic", "synthetic", "dangerous", "image", "app-offset", "synthetic-table", lo + at, hi + at, "synthetic",
        sha256_16=digest),)) for at in (0, SYNTHETIC_SHIFT))
    return protected.FamilyData("synthetic", (), "", images, (), ())


@pytest.fixture(autouse=True, scope="session")
def _synthetic_protected_layout():
    """An image that is not listed and has no listed layout cannot be changed; list the synthetic ones. Their writer moves
    the partitions when the application stream changes size, so this one record is matched by table and 0109 length."""
    from mstarfw import protected_layout
    from mstarfw.image import flashplan

    docs, same, record = protected_layout.layout_docs, protected_layout._same_layout, _synthetic_family()

    def matches(table_at, entries, im):
        if im.name != "synthetic":
            return same(table_at, entries, im)
        return table_at == im.table and any(i == 0x109 and n == SYNTHETIC_0109 and a < SYNTHETIC_END for i, a, n in entries)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(protected_layout, "layout_docs", lambda: (*docs(), record))
        patch.setattr(protected_layout, "_same_layout", matches)
        # they stand in for the Dell UP2718Q: without a write policy every changed copy is marked "for the emulator only"
        patch.setitem(flashplan.FAMILIES, "synthetic", flashplan.FAMILIES["dell-up2718q"])
        yield


@pytest.fixture(autouse=True)
def _needs_firmware(request):
    """Skip a test that names a real image (as a module constant or a parameter) when that file is absent."""
    if request.node.get_closest_marker("needs_dump") is None:
        return
    images = (DELL, KTC, GP27U, LG)
    named = [request.module.__dict__.get(n) for n in request.function.__code__.co_names]
    params = list(getattr(getattr(request.node, "callspec", None), "params", {}).values())
    for p in images:
        if p in [x for x in named + params if isinstance(x, Path)] and not p.exists():
            pytest.skip(f"your own copy is needed: {p.relative_to(REPO)}")


@pytest.fixture(scope="session", params=sorted(real_image_paths()))
def real_image(request) -> tuple[str, bytes]:
    """(label, firmware bytes) for each real image; skipped when absent or a Git LFS pointer."""
    from mstarfw.image import identify

    path = real_image_paths()[request.param]
    if path is None:
        pytest.skip(f"{request.param}: image absent")
    data = path.read_bytes()
    if data.startswith(identify.LFS_PREFIX):
        pytest.skip(f"{request.param}: Git LFS pointer")
    return request.param, identify.read_firmware(path)


@pytest.fixture(scope="session")
def dell_bytes():
    if not DELL.exists():
        pytest.skip("Dell flash dump absent")
    return DELL.read_bytes()


@pytest.fixture(scope="session")
def lg_bytes():
    if not LG.exists():
        pytest.skip("LG image absent")
    return LG.read_bytes()


@pytest.fixture()
def synth():
    from mstarfw import synthetic

    return synthetic.build_image()


@pytest.fixture()
def synth_file(synth, tmp_path) -> Path:
    """The synthetic image written to <tmp>/synth.bin (for CLI tests)."""
    p = tmp_path / "synth.bin"
    p.write_bytes(synth)
    return p


@pytest.fixture()
def synth_patched(synth) -> bytes:
    """A patched copy of the synthetic image: bitmap partition 0810 replaced (via mstarfw.image.edit), same layout otherwise."""
    from mstarfw import synthetic
    from mstarfw.image import edit
    from mstarfw.image.model import FirmwareImage

    return edit.replace_partition(FirmwareImage.parse(synth), 0x810, synthetic.make_bitmaps(seed=5), allow_resize=True).image.to_bytes()


def pytest_addoption(parser):
    parser.addoption("--update-golden", action="store_true", default=False,
                     help="rewrite tests/golden/** from the current output instead of comparing")


class Golden:
    """Compare text against tests/golden/<name>.txt. `compare` records a unified diff on mismatch (or rewrites the file
    with --update-golden); `assert_ok` fails once for the whole test, listing every differing file."""

    root = Path(__file__).parent / "golden"

    def __init__(self, update: bool, tmp: Path):
        self.update, self.tmp, self.failures, self.compared = update, tmp, [], 0

    def normalise(self, text: str) -> str:
        return text.replace(str(REPO), "<REPO>").replace(str(self.tmp), "<TMP>").replace(str(self.tmp.resolve()), "<TMP>")

    def ships(self, name: str) -> bool:
        """A snapshot of real firmware is not shipped and never written here: such a file is compared only when you keep one yourself."""
        return (self.root / f"{name}.txt").exists()

    def compare(self, name: str, text: str) -> None:
        import difflib

        path = self.root / f"{name}.txt"
        text = self.normalise(text).rstrip("\n") + "\n"
        self.compared += 1
        if self.update:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            return
        if not path.exists():
            self.failures.append(f"{name}: no golden file {path.relative_to(self.root.parent)} (run with --update-golden)")
            return
        want = path.read_text()
        if want != text:
            diff = "".join(list(difflib.unified_diff(want.splitlines(True), text.splitlines(True), f"golden/{name}.txt", "actual", n=2))[:60])
            self.failures.append(f"{name}:\n{diff}")

    def assert_ok(self) -> None:
        assert not self.failures, "golden mismatch (rerun with --update-golden if intended):\n" + "\n".join(self.failures)


@pytest.fixture()
def golden(request, tmp_path) -> Golden:
    return Golden(request.config.getoption("--update-golden"), tmp_path)


def pytest_collection_modifyitems(config, items):
    import os

    if os.environ.get("MSTARFW_SLOW") or "slow" in (config.getoption("-m") or ""):
        return
    skip = pytest.mark.skip(reason="slow: set MSTARFW_SLOW=1 or run with -m slow")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)

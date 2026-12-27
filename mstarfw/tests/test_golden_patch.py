"""Golden snapshot of `patch check` and `patch list` on the synthetic image."""

import pytest

from patchlib import image, toml
from test_golden import run

pytestmark = pytest.mark.golden


def test_patch_check_synthetic(golden, tmp_path):
    data = image()
    img, pf = tmp_path / "synthetic.bin", tmp_path / "p.toml"
    img.write_bytes(data)
    pf.write_text(toml(data))
    golden.compare("patch-check/synthetic", run(["patch", "check", pf, img]))
    golden.compare("patch-list/synthetic", run(["patch", "list", "--dir", tmp_path, "--image", img]))
    golden.assert_ok()

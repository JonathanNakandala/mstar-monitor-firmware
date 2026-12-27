"""Golden snapshot for `names transfer` on a synthetic listing pair (deterministic; no real data)."""

import pytest

from mstarfw import synthetic
from mstarfw.image.transfer import LABEL_SHIFT
from test_golden import run
from test_transfer import make_funcs, make_listing

pytestmark = pytest.mark.golden


def test_names_transfer(golden, tmp_path):
    funcs = make_funcs(6, seed=5)
    sl, ss = make_listing(funcs, 0x204000)
    dl, _ = make_listing(funcs[3:] + funcs[:3], 0x300000, jal_to=0x310000, vary=0x40)
    (tmp_path / "src.lst").write_text("\n".join(sl) + "\n")
    (tmp_path / "dst.lst").write_text("\n".join(dl) + "\n")
    (tmp_path / "index.tsv").write_text("address\tsize\tname\tsubsystem\n" + "".join(
        f"0x{s - LABEL_SHIFT:08x}\t{len(b) * 3 + 2}\tosd_fn_{i}\tosd_menu\n" for i, (s, b) in enumerate(zip(ss, funcs))))
    (tmp_path / "fw.bin").write_bytes(synthetic.build_image())
    args = ["names", "transfer", "--from", tmp_path / "fw.bin", "--index", tmp_path / "index.tsv", "--to", tmp_path / "fw.bin",
            "--from-listing", tmp_path / "src.lst", "--to-listing", tmp_path / "dst.lst", "--no-color"]
    golden.compare("names-transfer/synthetic", run(args + ["--tsv", tmp_path / "proposals.tsv"]))
    golden.compare("names-transfer/synthetic-tsv", (tmp_path / "proposals.tsv").read_text())
    golden.assert_ok()

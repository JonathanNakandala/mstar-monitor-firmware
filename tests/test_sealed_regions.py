"""Sealed regions of a build come from the base image: no file of their own, no accessor, no command that stores them. Synthetic images only."""
import json
import pickle

import pytest
import typer
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.build import fields
from mstarfw.build import manifest as man
from mstarfw.build import sealed
from mstarfw.cli import app
from mstarfw.commands import build as build_cmd
from mstarfw.core.errors import FormatError, RefusedError

CANARY = bytes.fromhex("c3a1f00d5e77b9042d6e8a13") * 3  # synthetic pattern, planted in a sealed raw partition
runner = CliRunner()
cli = typer.Typer()
build_cmd.register(cli)


@pytest.fixture(scope="module")
def image():
    return fields.apply(synthetic.build_image(signature=True, raw_partitions={0x817: b"\x00" * 16 + CANARY + b"\x00" * 16}))


def _ref(image, region):
    r = next(x for x in sealed.sealable(image) if x.id == region)
    return sealed.FromBase(image).ref(r.sha), r


def test_sealed_regions_include_secure_r2_and_key_partition(image):
    assert {"boot", "partition-0109", "partition-0817"} <= {r.id for r in sealed.sealable(image)}


def test_a_reference_only_writes_into_the_new_image(image):
    ref, r = _ref(image, "partition-0817")
    for text in (repr(ref), str(ref), json.dumps(ref.to_json())):
        assert CANARY.hex() not in text and "redacted" in text
    with pytest.raises(RefusedError):
        bytes(ref)
    with pytest.raises(RefusedError):
        pickle.dumps(ref)
    assert not [a for a in dir(ref) if not a.startswith("_") and a not in ("length", "sha16", "write_into", "to_json")]
    buf = bytearray(len(image))
    ref.write_into(buf, r.start)
    assert buf[r.start:r.end] == image[r.start:r.end]
    with pytest.raises(FormatError):
        ref.write_into(bytearray(4), 0)


def test_unknown_hash_and_missing_base_are_refused(image):
    with pytest.raises(RefusedError, match="no sealed region with hash"):
        sealed.FromBase(image).ref("0" * 16)
    with pytest.raises(RefusedError, match="--base"):
        sealed.FromBase(None).ref("0" * 16)


def test_build_run_needs_only_the_base_and_leaves_no_other_file(tmp_path, image):
    (tmp_path / "base.bin").write_bytes(image)
    (tmp_path / "m.json").write_text(json.dumps(man.from_image(image, "x")))
    r = runner.invoke(cli, ["build", "run", str(tmp_path / "m.json"), str(tmp_path / "out.bin"), "--base", str(tmp_path / "base.bin")])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "out.bin").read_bytes() == image
    assert sorted(p.name for p in tmp_path.iterdir()) == ["base.bin", "m.json", "out.bin"]
    r = runner.invoke(cli, ["build", "run", str(tmp_path / "m.json"), str(tmp_path / "o2.bin"), "--no-base"])
    assert r.exit_code == 3 and not (tmp_path / "o2.bin").exists()


@pytest.mark.parametrize("gone", [["seal", "put", "x"], ["pm", "discover", "x"], ["pm", "extract", "x", "y", "--i-know-no-key-range"], ["build", "run", "x", "--store", "y"]])
def test_no_command_opens_or_stores_key_areas(gone):
    assert runner.invoke(app, gone).exit_code == 2  # usage error: the command or option does not exist

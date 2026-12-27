"""Golden snapshots of `unpack` output (partition table, no paths) on synthetic and real images."""

import json

import pytest
from typer.testing import CliRunner

from mstarfw.cli import app
from test_golden import subjects  # noqa: F401  (same locator as the other golden tests)

pytestmark = pytest.mark.golden
runner = CliRunner()


def test_unpack_golden(golden, tmp_path):
    for label, path in subjects(tmp_path).items():
        d = tmp_path / f"tree-{label}"
        r = runner.invoke(app, ["unpack", str(path), str(d), "--json"])
        man = json.loads(r.stdout)["data"]
        man["source"]["path"] = "<src>"
        golden.compare(f"unpack/{label}", f"exit={r.exit_code}\n" + json.dumps(man, indent=1, sort_keys=True) + "\n")
    golden.assert_ok()

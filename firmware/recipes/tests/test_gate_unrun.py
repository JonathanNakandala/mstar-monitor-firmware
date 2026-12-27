"""gate_unrun.py: which changed bytes lie in code nothing runs (made-up data, no firmware)."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare  # noqa: E402
import gate_unrun  # noqa: E402

B = compare.APP_BASE


def files(tmp_path, unrun):
    app = tmp_path / "app.bin"
    app.write_bytes(b"x" * 64)
    base = tmp_path / "unrun.json"
    base.write_text(json.dumps({"app_sha256": hashlib.sha256(app.read_bytes()).hexdigest(), "unrun": unrun}))
    return base, app


def test_only_changed_bytes_inside_unrun_code_warn(tmp_path):
    base, app = files(tmp_path, [[B + 3, B + 6], [B + 10, B + 20]])
    edits = [(0, b"aaa", b"bbb", "run"), (2, b"abcd", b"abXd", "half"), (8, b"a" * 4, b"b" * 4, "edge")]
    found = gate_unrun.check(edits, base, app)
    assert found["status"] == "ok"
    assert [(r["source"], r["unrun_bytes"]) for r in found["ranges"]] == [("half", 1), ("edge", 2)]


def test_missing_and_stale_baselines_say_so(tmp_path):
    base, app = files(tmp_path, [])
    assert gate_unrun.check([], tmp_path / "none.json", app)["status"] == "no baseline"
    app.write_bytes(b"y")
    assert gate_unrun.check([], base, app)["status"] == "stale baseline"

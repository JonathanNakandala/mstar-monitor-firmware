"""Storage faults around the Python flasher (Rust port, step 1): recorder off changes nothing, on is deterministic,
and a failure at any filesystem step leaves a session that can be finished or a chip that was not touched."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # importlib mode: the helpers next to this file

import fwtool_storage as storage  # noqa: E402
import fwtool_trace as golden  # noqa: E402
from fwtool import journal  # noqa: E402
from test_fwtool import BASE, RESOURCE  # noqa: E402

pytestmark = pytest.mark.usefixtures("_synthetic_protected_domains")


def test_the_wrapper_is_removed_again() -> None:
    before = journal.os
    with storage.Storage().installed():
        assert journal.os is not before
    assert journal.os is before and "open" not in vars(journal)


def test_recorder_installed_but_silent_gives_the_golden_trace(tmp_path) -> None:
    held = json.loads(golden.GOLDEN.read_text())["scenarios"]["apply"]
    run = storage.Run(tmp_path, "apply", record_storage=False)
    assert [run.outcome] == held["outcome"]
    assert (run.trace.calls, run.trace.digest.hexdigest()) == (held["calls"], held["trace"])


def test_every_save_has_all_its_steps() -> None:
    steps = storage.count("apply")
    one = ["open", "write", "fsync", "replace", "dir-open", "dir-fsync"]
    assert steps[:6] == [f"backup.bin:{s}" for s in one] and steps[6:12] == [f"target.bin:{s}" for s in one]
    assert len(steps) == 6 * 14  # backup, target, and 12 journal saves for five sectors


@pytest.mark.parametrize("mode", storage.MODES)
@pytest.mark.parametrize("fail_at", range(1, 6 * 14 + 1, 17))
def test_a_fault_is_deterministic(mode, fail_at, tmp_path) -> None:
    first = storage.Run(tmp_path / "a", "apply", fail_at, mode == "sticky").result()
    assert first == storage.Run(tmp_path / "b", "apply", fail_at, mode == "sticky").result()


def _finish(run: storage.Run, method: str) -> str:
    run.bridge.reconnect()
    return golden._outcome(lambda: getattr(golden._engine(run.bridge), method)(run.session))


SWEEPS = [pytest.param(s, m, marks=() if (s, m) == ("apply", "once") else pytest.mark.slow, id=f"{s}-{m}")
          for s in storage.SCENARIOS for m in storage.MODES]


@pytest.mark.parametrize(("scenario", "mode"), SWEEPS)
def test_a_fault_at_every_step_stays_recoverable(scenario, mode, tmp_path) -> None:
    for fail_at in range(1, len(storage.count(scenario)) + 1):
        run = storage.Run(tmp_path / str(fail_at), scenario, fail_at, mode == "sticky")
        where = f"{scenario} {mode} step {fail_at} {run.storage.steps[fail_at - 1]}"
        assert run.outcome == "OSError", where
        session = run.session
        for name, whole in (("backup.bin", BASE), ("target.bin", RESOURCE)):
            path = session / name
            assert not path.exists() or path.read_bytes() == whole, where  # never half a file under its name
        if not (session / "journal.json").exists():
            assert bytes(run.bridge.memory) == BASE, where  # nothing erased without a journal
            continue
        journal.Journal.load(session)
        method = "restore" if scenario == "restore" else "resume"
        assert _finish(run, method).startswith("done"), where
        assert bytes(run.bridge.memory) == (BASE if method == "restore" else RESOURCE), where


@pytest.mark.slow
def test_the_matrix_matches_the_baseline() -> None:
    held = json.loads(storage.BASELINE.read_text())
    if held["base_sha256"] != golden.inputs():
        pytest.skip("another zlib built the synthetic base")
    assert held["scenarios"] == storage.matrix()

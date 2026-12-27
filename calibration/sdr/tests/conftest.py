import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # sdr_support


@pytest.fixture(autouse=True)
def private_place(tmp_path, monkeypatch):
    """The private folder of these tests. No test can reach the real one."""
    from fwtool import private

    monkeypatch.setenv(private.ENV, str(tmp_path / "private"))

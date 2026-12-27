"""The simulated monitor for these tests: the firmware's own C files, built for this computer."""

import sys
from pathlib import Path

import pytest
from liveloop import fake

sys.path.insert(0, str(Path(__file__).parent))  # liveloop_support


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    try:
        fake.sources()
    except FileNotFoundError as e:
        pytest.skip(str(e))
    return fake.build(tmp_path_factory.mktemp("live"))

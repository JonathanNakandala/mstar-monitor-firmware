import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
for folder in (HERE, HERE / "examples/light"):
    sys.path.insert(0, str(folder))

DUMP = Path(os.environ.get("PM8051_DUMP", HERE.parent / "firmware-library/UP2718Q-full-1.bin"))


@pytest.fixture(scope="session")
def sdcc():
    if not shutil.which("sdcc"):
        pytest.skip("SDCC is not installed")


@pytest.fixture(scope="session")
def core():
    import mcu8051

    if not mcu8051.library_path().is_file():
        pytest.skip(f"the emulator library is not built: {mcu8051.BUILD}")


@pytest.fixture(scope="session")
def dump():
    if not DUMP.is_file():
        pytest.skip(f"needs your own Dell UP2718Q dump as {DUMP}")
    return DUMP


@pytest.fixture(scope="session")
def extracted(dump, tmp_path_factory):
    """The dump's standby program, as a reader would extract it."""
    folder = tmp_path_factory.mktemp("pm") / "pm"
    subprocess.run([sys.executable, "-m", "mstarfw", "pm", "extract", str(dump), str(folder)], check=True, capture_output=True)
    return folder

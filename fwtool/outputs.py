"""New files for the offline commands: an existing file is never replaced, an input file included.

Not for what is meant to be written again (the --simulate file, a session's journal, the ledger).
"""

import os
from collections.abc import Mapping
from pathlib import Path


class OutputExists(Exception):
    pass


def _refuse(paths: list[Path]) -> None:
    # lexists: a symlink counts as existing even when it points at nothing
    if clash := [str(path) for path in paths if os.path.lexists(path)]:
        raise OutputExists(f"{', '.join(clash)} exists; never overwritten")


def write_new(outputs: Mapping[Path, bytes]) -> None:
    """Write every file, or none: all paths are checked first, and each is created exclusively."""
    _refuse(list(outputs))
    made: list[Path] = []
    try:
        for path, data in outputs.items():
            try:
                f = open(path, "xb")
            except FileExistsError as e:  # appeared since the check
                raise OutputExists(f"{path} exists; never overwritten") from e
            made.append(path)
            with f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
    except BaseException:
        for path in made:  # only files this call created
            path.unlink(missing_ok=True)
        raise
    for parent in {path.parent for path in outputs}:
        directory = os.open(parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

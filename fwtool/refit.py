"""The application stream of a patched build, kept as stock outside a few windows, so that a flash
writes few sectors (`compiler/flashfit.py`, the one encoder that patchkit uses too).

The result has exactly the stock stream's length, so it has no spare bytes: the caller forces the
CRC-32 with bytes elsewhere in the checked range. No checksum or signature is computed here.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import structlog

from . import layout

log = structlog.stdlib.get_logger()

FLASHFIT = Path(__file__).resolve().parents[1] / "compiler" / "flashfit.py"


def _flashfit() -> ModuleType:
    if found := sys.modules.get("flashfit"):
        return found
    spec = importlib.util.spec_from_file_location("flashfit", FLASHFIT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["flashfit"] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules["flashfit"]
        raise
    return module


def fit(base: bytes, start: int, length: int, content: bytes) -> bytes | None:
    """`length` bytes that inflate to `content` and equal the stock stream at `start` outside a few
    windows, or None when that cannot be done. The sector in which the stream ends is shared with
    what follows it and is never changed."""
    limit = (start + length) // layout.SECTOR * layout.SECTOR
    if limit <= start:
        return None
    flashfit = _flashfit()
    try:
        packed, _ = flashfit.Fitter(base[start : start + length], content, base=start,
                                    limit=limit).fit()
    except flashfit.NoFit as e:
        log.warning("The stock stream cannot be kept: the whole application is recompressed, "
                    "which rewrites most of its sectors", reason=str(e))
        return None
    return packed

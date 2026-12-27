"""mstarfw: read, extract, re-encode and rebuild MStar scaler firmware images (offline).

Layout: `core` (errors, io, checksums, containers), `image` (identify, extract, lint, flashplan, compare, facts),
`formats` (fonts, strings, tables, bitmaps, EDID, OSD text), `codecs`, `matrix`, `commands` (one module per CLI
command, listed in `commands/registry.py`), `cli`. See the "Developing" section of mstarfw/README.md.
"""

from __future__ import annotations

import importlib
from typing import Any

__version__ = "0.1.0"  # x-release-please-version

# Pre-0.2 flat module names. `from mstarfw import tables` still works through this table; new code imports the real path.
_MOVED = {
    "errors": "core.errors", "io": "core.io", "checksums": "core.checksums", "containers": "core.containers",
    "facts": "image.facts", "identify": "image.identify", "extract": "image.extract", "flashplan": "image.flashplan",
    "lint": "image.lint", "archive": "image.archive", "compare": "image.compare", "fontformats": "formats.fontformats",
    "fontimages": "formats.fontimages", "stringformats": "formats.stringformats", "tables_io": "formats.tables_io",
    "images": "formats.images", "osdtext": "formats.osdtext", "menutext": "formats.menutext", "edid": "formats.edid",
    "tables": "formats.tables",
}


def __getattr__(name: str) -> Any:
    if name in _MOVED:
        return importlib.import_module(f"{__name__}.{_MOVED[name]}")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

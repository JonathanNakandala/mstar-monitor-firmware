"""Anchor-byte policy for committed recipes.

A recipe that is committed to the repository holds at most `MAX_LITERAL_BYTES` (32) bytes of vendor data in any one
guard or signature. A longer one is stored as the first 16 hex characters of its sha256 plus its length, and the tool
verifies the hash over the user's own image before it acts:

* TOML patch (`mstarfw/patches/*.toml`): keep `old`/`new` for the bytes that change, and add `anchor_sha256_16`,
  `anchor_len`, `anchor_before` for the surrounding window (`image/patchfile.py`, checked in `image/patchrun.py`).
* fwtool JSON patch (`fwtool/patches/*.json`): `expected_sha256_16` plus `length` instead of `expected`, and
  the same `anchor_*` window (`fwtool/manifest.py`).
* Picture-table catalogue (`data/picture_tables.json`): `signature_hex` is the 32-byte prefix and
  `signature_sha256_16` plus `signature_len` cover the whole signature (`formats/tables/scan.py: _sig_hits`).

`lint_file` and `lint_repo` report every literal that is longer than the cap. Nothing here reads an image.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

MAX_LITERAL_BYTES = 32

_HEX = re.compile(r"^[0-9a-fA-F ]+$")


def _nbytes(v: object) -> int:
    """Length in bytes of a hex string value, 0 for anything that is not hex (a shingle fingerprint has a `point:` prefix)."""
    if not isinstance(v, str):
        return 0
    if ":" in v:
        v = v.rsplit(":", 1)[1]  # shingle fingerprint "point:skeleton-hex"
    v = v.replace(" ", "")
    return len(v) // 2 if v and _HEX.match(v) else 0


def _walk(node: object, keys: set[str], where: str, out: list[tuple[str, int]]) -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            if k in keys and _nbytes(v) > MAX_LITERAL_BYTES:
                out.append((f"{where}.{k}", _nbytes(v)))
            else:
                _walk(v, keys, f"{where}.{k}", out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _walk(v, keys, f"{where}[{i}]", out)


def lint_file(path: str | Path) -> list[tuple[str, int]]:
    """[(location, bytes)] for every literal anchor in the recipe file `path` that is longer than `MAX_LITERAL_BYTES`.
    Checked keys: `old`, `anchor` (TOML), `expected` (fwtool JSON), `signature_hex` (picture tables). `new` and `replacement`
    are our own bytes and are not limited here (they are the same length as `old`/`expected`)."""
    p = Path(path)
    out: list[tuple[str, int]] = []
    if p.suffix == ".toml":
        _walk(tomllib.loads(p.read_text(encoding="utf-8")), {"old", "anchor"}, p.name, out)
    elif p.suffix == ".json":
        _walk(json.loads(p.read_text(encoding="utf-8")), {"expected", "signature_hex"}, p.name, out)
    return out


def recipe_files(root: str | Path) -> list[Path]:
    """The committed recipe files the policy covers, under repository root `root`."""
    r = Path(root)
    files = sorted((r / "mstarfw" / "patches").glob("*.toml")) + sorted((r / "fwtool" / "patches").glob("*.json"))
    return files + [f for f in [r / "mstarfw" / "src" / "mstarfw" / "data" / "picture_tables.json"] if f.is_file()]


def lint_repo(root: str | Path) -> dict[str, list[tuple[str, int]]]:
    """{file: violations} for every recipe file with at least one literal longer than the cap (empty when the repo complies)."""
    bad = {}
    for f in recipe_files(root):
        v = lint_file(f)
        if v:
            bad[str(f)] = v
    return bad

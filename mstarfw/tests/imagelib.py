"""Where your own copies of real firmware images go. None are shipped: tests that need one are skipped without it.

    firmware-library/UP2718Q-full-1.bin                a 16 MiB flash dump of a Dell UP2718Q
    firmware-library/mstar/mst9u4/<monitor>/...        update images, named by `mstarfw library organise`

`MSTARFW_DOUGH_ARCHIVE` names a folder with a MANIFEST.csv and the Dough update packages."""

import csv
import functools
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LIBRARY = REPO / "firmware-library" / "mstar" / "mst9u4"


def _library(folder: str, pattern: str) -> Path:
    """The first matching file, or a path that does not exist."""
    return next(iter(sorted((LIBRARY / folder).glob(pattern))), LIBRARY / folder / "absent.bin")


DELL = REPO / "firmware-library" / "UP2718Q-full-1.bin"
LG = _library("lg-28mq780", "*_3.03_update-image_*.bin")
KTC = _library("ktc-m27p20p", "*_update-image_*.bin")
GP27U = _library("cooler-master-gp27u", "*_update-image_*.bin")
DOUGH = Path(os.environ.get("MSTARFW_DOUGH_ARCHIVE", REPO / "firmware-library" / "dough-archive"))
MSTAR_MODELS = {"ES07D02", "ES07D03", "ES07DC9"}


@functools.lru_cache(maxsize=None)
def _dough_paths() -> dict[str, Path]:
    """label -> ZIP path for every distinct MStar scaler package in the Dough archive."""
    manifest = DOUGH / "MANIFEST.csv"
    if not manifest.exists():
        return {}
    seen: set[str] = set()
    out: dict[str, Path] = {}
    with manifest.open(newline="") as fh:
        for r in csv.DictReader(fh):
            if r["component"] == "scaler" and set(r["models"].split("|")) & MSTAR_MODELS and r["sha256"] not in seen:
                seen.add(r["sha256"])
                out[f"dough-{Path(r['local_path']).stem}"] = DOUGH / r["local_path"]
    return out


@functools.lru_cache(maxsize=None)
def _real_image_paths() -> tuple[tuple[str, Path | None], ...]:
    """Every real firmware image the tests know: label -> path (None when the file is absent)."""
    paths: dict[str, Path] = {"dell": DELL, "lg": LG, "ktc": KTC, "gp27u": GP27U, **_dough_paths()}
    return tuple((k, v if v.exists() else None) for k, v in paths.items())


def real_image_paths() -> dict[str, Path | None]:
    """A fresh dict each call (callers may mutate it); the files are looked for once per process."""
    return dict(_real_image_paths())

"""Is a write to this monitor unfinished? Looked up in its private folder, before anything that would restart it.

A monitor with half written flash still runs from memory. A reset or a power cut then starts what is in the flash, and
that may be the end of it. Files only, and standard library only. What cannot be read counts as unfinished.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from .private import Folder

RECOVER = "*.recover.json"  # the progress file of `fwtool hdmi recover`


class Unfinished(Exception):
    """A write may be unfinished. Nothing was sent."""


def _utc(text: str) -> datetime:
    """A time from a journal (local, without a zone) or from the record file (UTC)."""
    return datetime.fromisoformat(text).astimezone(UTC)


def _last(journal: dict) -> datetime:
    """When the session was last written to."""
    return max(_utc(t) for t in [journal["created"], *(e["time"] for e in journal.get("events", []))])


def _cut(journal: dict) -> bool:
    """Whether the session erased something and did not end with a whole chip that was read back and matched."""
    if journal.get("complete") is True and journal.get("in_progress") is None and not journal.get("unsettled"):
        return False
    # The journal is saved with `sector_start` before each erase (Flasher._converge). Older formats have no events.
    return bool(journal.get("format_version", 1) < 3 or journal.get("in_progress") is not None or journal.get("unsettled")
                or journal.get("done") or any(e["kind"] == "sector_start" for e in journal["events"]))


def problems(folder: Folder) -> list[str]:
    """Why a write to this monitor may be unfinished; empty when nothing says so."""
    out: list[str] = []
    cut: dict[Path, str] = {}
    good = datetime.min.replace(tzinfo=UTC)  # the last time the whole chip was read back and matched
    for path in sorted(folder.sessions.glob("*/journal.json")) if folder.sessions.is_dir() else []:
        try:
            journal = json.loads(path.read_text(encoding="utf-8"))
            if journal.get("simulated") is True:
                continue
            if _cut(journal):
                cut[path.parent] = _last(journal)
            elif journal.get("complete") is True:
                good = max(good, _last(journal))
        except (OSError, ValueError, KeyError, AttributeError, TypeError) as e:
            out.append(f"the journal {path} cannot be read ({type(e).__name__})")
    out += [f"the session {p} is not finished" for p, when in cut.items() if when >= good]
    ledger = folder.records / "ledger.json"
    if ledger.exists():
        try:
            units = json.loads(ledger.read_text(encoding="utf-8"))["units"]
            route = [r for u in units if u["label"] == folder.label for r in u["records"] if r["experiment"] == "E21"]
            if route and route[-1]["outcome"] not in ("pass", "recovered") and _utc(route[-1]["at"]) > good:
                out.append("the last write without a programmer is recorded as not finished")
        except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
            out.append(f"the record file {ledger} cannot be read ({type(e).__name__})")
    for path in sorted(folder.root.rglob(RECOVER)) if folder.root.is_dir() else []:
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
            if state.get("plan") or state.get("writing") or state.get("baseline"):
                out.append(f"a repair over HDMI is not finished ({path})")
        except (OSError, ValueError, AttributeError) as e:
            out.append(f"{path} cannot be read ({type(e).__name__})")
    return out


WHAT_TO_DO = ("Do NOT reset the monitor, do not press its power button and do not take its power away: it still runs. "
              "Finish the write with `fwtool resume --session NAME --unit LABEL --write`, or undo it with `fwtool restore "
              "--session NAME --unit LABEL --write` (add --no-programmer if it was started so). For a repair over HDMI run "
              "the same `fwtool hdmi recover` command again with --held")


def check(folder: Folder) -> None:
    if found := problems(folder):
        raise Unfinished("a write to this monitor may be unfinished: " + "; ".join(found) + ". " + WHAT_TO_DO)

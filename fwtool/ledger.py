"""The record file: which steps were seen working on which monitor. It decides what may be written.

`<private folder>/<label>/records/ledger.json` (private.py). It holds hashes, UTC times, step codes (steps.py) and
outcomes from a fixed list, never a serial number. The project ships none: every monitor starts with no records, so
with no right to be written. mstarfw has the same schema (mstarfw.ledger/1); `validate` below mirrors it.

Fail closed: a missing file is empty (no records, so no write); a damaged or invalid one, or one in a folder where
private files may not be, raises `LedgerError`, and `load_or_empty` reports no records plus the reason.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import private
from .journal import write_durably

SCHEMA = "mstarfw.ledger/1"
FILE_NAME = "ledger.json"
OUTCOMES = ("pass", "fail", "aborted", "recovered")

LABEL = re.compile(r"^[a-z0-9-]{1,32}$")
FAMILY = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
JEDEC = re.compile(r"^[0-9a-f]{6}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
EXPERIMENT = re.compile(r"^E[0-9]{1,2}$")
UTC = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
HEX_RUN = re.compile(r"[0-9a-fA-F]{8,}")
MAC = re.compile(r"(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}")
SERIAL_KEY = re.compile(r"serial|mac|edid|\bsn\b|imei|uuid", re.I)
UNIT_KEYS = {"label", "family", "jedec", "size", "records"}
RECORD_KEYS = {"experiment", "outcome", "at", "session_sha256"}
RECORD_OPTIONAL = {"image_sha256"}


class LedgerError(Exception):
    """The ledger location or content was refused. Nothing is granted."""


def resolve_dir(label: str | None, folder: Path | None = None) -> Path:
    """Where the records of `label` are. `folder`: the base folder, when not the default one."""
    try:
        return private.of(label, folder).records
    except private.PlaceRefused as e:
        raise LedgerError(str(e)) from e


def check_location(directory: Path) -> None:
    if reason := private.place_problem(directory):
        raise LedgerError(f"the records may not be there: {reason}")


def validate(doc: object) -> None:
    """Hand-written mirror of ledger.schema.json plus the contents rules (no serials, MACs or stray hex)."""
    if not isinstance(doc, dict) or set(doc) != {"schema", "units"} or doc["schema"] != SCHEMA:
        raise LedgerError(f"ledger must be an object with exactly 'schema' = {SCHEMA!r} and 'units'")
    if not isinstance(doc["units"], list):
        raise LedgerError("'units' must be a list")
    seen: set[str] = set()
    for unit in doc["units"]:
        if not isinstance(unit, dict) or set(unit) != UNIT_KEYS:
            raise LedgerError(f"unit fields must be exactly {sorted(UNIT_KEYS)}")
        label = unit["label"]
        if not isinstance(label, str) or not LABEL.match(label):
            raise LedgerError("unit label must match [a-z0-9-]{1,32}")
        if re.search(r"[0-9]{6,}", label) or SERIAL_KEY.search(label) or HEX_RUN.search(label):
            raise LedgerError("unit label looks like a serial number, MAC or id; choose a plain name of your own")
        if label in seen:
            raise LedgerError(f"duplicate unit label {label!r}")
        seen.add(label)
        if not (isinstance(unit["family"], str) and FAMILY.match(unit["family"])):
            raise LedgerError("unit family must be a family id")
        if not (isinstance(unit["jedec"], str) and JEDEC.match(unit["jedec"])):
            raise LedgerError("unit jedec must be 6 lowercase hex digits")
        if not (isinstance(unit["size"], int) and not isinstance(unit["size"], bool) and unit["size"] > 0):
            raise LedgerError("unit size must be a positive integer")
        if not isinstance(unit["records"], list):
            raise LedgerError("'records' must be a list")
        for rec in unit["records"]:
            _validate_record(rec)


def _validate_record(rec: object) -> None:
    if not isinstance(rec, dict) or not RECORD_KEYS <= set(rec) <= RECORD_KEYS | RECORD_OPTIONAL:
        raise LedgerError(f"record fields must be {sorted(RECORD_KEYS)} plus optional {sorted(RECORD_OPTIONAL)}")
    for key, value in rec.items():
        if SERIAL_KEY.search(key):
            raise LedgerError(f"record field {key!r} looks like an identity field")
        if not isinstance(value, str):
            raise LedgerError(f"record field {key!r} must be a string")
    if not EXPERIMENT.match(rec["experiment"]):
        raise LedgerError("record experiment must look like E1")
    if rec["outcome"] not in OUTCOMES:
        raise LedgerError(f"record outcome must be one of {OUTCOMES}")
    if not UTC.match(rec["at"]):
        raise LedgerError("record time must be UTC like 2026-01-01T00:00:00Z")
    for key in ("session_sha256", "image_sha256"):
        if key in rec and not SHA256.match(rec[key]):
            raise LedgerError(f"record {key} must be 64 lowercase hex digits")
    for key in ("experiment", "outcome", "at"):
        if HEX_RUN.search(rec[key]) or MAC.search(rec[key]):
            raise LedgerError(f"record {key} contains a hex run")


@dataclass
class Ledger:
    path: Path
    units: list[dict] = field(default_factory=list)

    def records_for(self, label: str) -> list[dict]:
        return [dict(r) for u in self.units if u["label"] == label for r in u["records"]]

    def add_unit(self, label: str, family: str, jedec: str, size: int) -> None:
        """Add a unit with no records, in memory only; `append` writes it together with its first record."""
        unit = {"label": label, "family": family, "jedec": jedec, "size": size, "records": []}
        validate({"schema": SCHEMA, "units": [*self.units, unit]})
        self.units = [*self.units, unit]

    def append(self, label: str, record: dict) -> None:
        """Append a record to a known unit, validate the whole document, then write it atomically."""
        unit = next((u for u in self.units if u["label"] == label), None)
        if unit is None:
            raise LedgerError(f"no unit {label!r} in the ledger")
        candidate = {"schema": SCHEMA, "units": [dict(u, records=[*u["records"]]) for u in self.units]}
        next(u for u in candidate["units"] if u["label"] == label)["records"].append(dict(record))
        validate(candidate)
        try:
            private.make(self.path.parent)
        except private.PlaceRefused as e:
            raise LedgerError(str(e)) from e
        write_durably(self.path, (json.dumps(candidate, indent=2) + "\n").encode())
        self.units = candidate["units"]


def read(path: Path) -> Ledger:
    """The ledger in the file `path`, validated."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise LedgerError(f"the record file {path} is unreadable or not JSON: {e}") from e
    validate(doc)
    return Ledger(path, doc["units"])


def load(directory: Path | None = None, *, label: str | None = None) -> Ledger:
    """Load `<directory>/ledger.json`; without a directory, the one of `label`. A missing file is an empty ledger;
    anything wrong raises LedgerError."""
    directory = (directory or resolve_dir(label)).resolve()
    check_location(directory)
    path = directory / FILE_NAME
    return read(path) if path.exists() else Ledger(path)


def load_or_empty(directory: Path | None = None, *, label: str | None = None) -> tuple[Ledger, str | None]:
    """Fail closed for callers that gate on records: (ledger, None) on success, (empty ledger, reason) on any refusal."""
    try:
        return load(directory, label=label), None
    except LedgerError as e:
        return Ledger((directory or Path(".")) / FILE_NAME), str(e)

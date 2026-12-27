"""manifest.json of an EEPROM backup, and loading a backup with its checks."""

import hashlib
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from . import regions

MANIFEST = "manifest.json"


class BackupError(Exception):
    """The backup cannot be used."""


class Entry(BaseModel):
    offset: int
    length: int
    verified: bool  # both read passes agreed
    sha256: str
    warning: str | None = None
    record_header_valid: bool | None = None  # calibration slots only
    differing_bytes: int | None = None


class Manifest(BaseModel):
    format_version: int = 2
    created: datetime = Field(default_factory=datetime.now)
    firmware: int | None = None  # Get VCP C9
    label: str | None = None  # the user's name for the monitor; older backups have none
    model: str | None = None
    complete: bool = False
    ranges: dict[str, Entry] = Field(default_factory=dict)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slot_header_ok(data: bytes) -> bool:
    """Byte 14 of a calibration record counts the enabled flags in bytes 0..13."""
    return data[14] != 0 and data[14] == sum(1 for b in data[:14] if b == 1)


class Backup(BaseModel):
    path: Path
    manifest: Manifest

    @classmethod
    def load(cls, path: Path) -> "Backup":
        try:
            manifest = Manifest.model_validate_json((path / MANIFEST).read_text())
        except (OSError, ValidationError) as e:
            raise BackupError(f"unusable backup {path}: {e}") from e
        return cls(path=path, manifest=manifest)

    def data(self, name: str) -> bytes:
        """A region's bytes, only if verified, unchanged and where the allowlist says."""
        region = regions.BY_NAME[name]
        entry = self.manifest.ranges.get(name)
        if entry is None or not entry.verified:
            raise BackupError(f"{name} is not in the backup as a verified dump")
        if (entry.offset, entry.length) != (region.start, region.length):
            raise BackupError(f"{name}: offset or length differs from the allowlist")
        try:
            data = (self.path / f"{name}.bin").read_bytes()
        except OSError as e:
            raise BackupError(f"{name}: {e}") from e
        if len(data) != region.length or sha256(data) != entry.sha256:
            raise BackupError(f"{name}.bin does not match the manifest")
        return data

"""Patch manifests (input) and build reports (output)."""

import hashlib
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

MAX_LITERAL_BYTES = 32  # anchor policy for the patch files kept here (enforced by a lint test, not by the loader): longer guards are a 16-hex hash and a length
_TARGET = re.compile(r"^(app|prefix|partition:[0-9a-f]{4})$")


class ManifestError(Exception):
    pass


class Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Patch(Strict):
    """Same-length replacement. `offset` is into the decompressed application, the decompressed
    partition, or (prefix) from the start of the prefix.

    The original bytes are guarded either by `expected` (the bytes themselves) or, in the hash-guarded form that
    keeps vendor bytes out of the file, by `expected_sha256` (sha256 of the original bytes) or `expected_sha256_16` (its first 16 hex
    characters, the form the anchor policy asks for when the guard is longer than MAX_LITERAL_BYTES) with `length`.

    Optional context window (all three or none): `anchor_sha256_16` is the first 16 hex characters of the sha256 of the
    `anchor_len` bytes that start `anchor_before` bytes before `offset`; it lets a patch that changes a few bytes guard the
    bytes around them without storing them."""

    target: str
    offset: int = Field(ge=0)
    expected: bytes | None = None
    expected_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    expected_sha256_16: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    length: int | None = Field(default=None, ge=1)
    anchor_sha256_16: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    anchor_len: int | None = Field(default=None, ge=1)
    anchor_before: int | None = Field(default=None, ge=0)
    replacement: bytes
    note: str

    @field_validator("target")
    @classmethod
    def known_target(cls, value: str) -> str:
        if not _TARGET.match(value):
            raise ValueError("target must be app, prefix or partition:xxxx")
        return value

    @field_validator("expected", "replacement", mode="before")
    @classmethod
    def from_hex(cls, value: object) -> object:
        return bytes.fromhex(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def same_length(self) -> "Patch":
        given = [x for x in (self.expected, self.expected_sha256, self.expected_sha256_16) if x is not None]
        if len(given) != 1:
            raise ValueError("give exactly one of expected (bytes), expected_sha256 or expected_sha256_16 (with length)")
        if self.expected is not None and self.length is not None:
            raise ValueError("length goes with a hash guard, not with expected")
        if self.expected is None and self.length is None:
            raise ValueError("a hash guard needs length")
        if (self.anchor_sha256_16 is None) != (self.anchor_len is None) or (self.anchor_before is not None and self.anchor_len is None):
            raise ValueError("anchor_sha256_16 and anchor_len go together (anchor_before optional)")
        size = len(self.expected) if self.expected is not None else self.length
        if not self.replacement or size != len(self.replacement):
            raise ValueError("expected and replacement must be non-empty and of equal length")
        return self

    def matches(self, original: bytes) -> bool:
        """True when `original` (the bytes at the patch offset) is what the patch was made against."""
        if self.expected is not None:
            return original == self.expected
        digest = hashlib.sha256(original).hexdigest()
        return len(original) == self.length and (digest == self.expected_sha256 if self.expected_sha256 else digest[:16] == self.expected_sha256_16)

    def anchor_matches(self, content: bytes) -> bool:
        """True when there is no context window, or the window around `offset` in `content` (the unpatched target) has the recorded hash."""
        if self.anchor_sha256_16 is None:
            return True
        start = self.offset - (self.anchor_before or 0)
        if start < 0 or start + self.anchor_len > len(content):
            return False
        return hashlib.sha256(content[start:start + self.anchor_len]).hexdigest()[:16] == self.anchor_sha256_16


class PatchSet(Strict):
    name: str
    description: str
    # What the patches fit, one of the two: the firmware (dellbase.KNOWN), as every patch file here has it, or the SHA-256
    # of one whole image. A file here must not have the second: it would name the dump of one monitor.
    firmware: str | None = None
    base_sha256: str | None = None
    patches: tuple[Patch, ...]
    # Offset in the prefix of four zero bytes used to force the header CRC back, for a patch set
    # that changes only the prefix. None: the default in builder.py.
    prefix_spare: int | None = Field(default=None, ge=0, le=0x37FC)
    # Flash address the patched application reads a module from, if it does.
    module_area: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def one_base(self) -> "PatchSet":
        if (self.firmware is None) == (self.base_sha256 is None):
            raise ValueError("give exactly one of firmware and base_sha256")
        return self

    @classmethod
    def load(cls, path: Path) -> "PatchSet":
        try:
            return cls.model_validate_json(path.read_text())
        except (OSError, ValueError, ValidationError) as e:
            raise ManifestError(f"unusable patch manifest {path}: {e}") from e

    @classmethod
    def load_all(cls, paths: list[Path]) -> "PatchSet":
        """One manifest, or several applied to the same base as one build (patches that overlap are refused by the builder)."""
        sets = [cls.load(path) for path in paths]
        if len(sets) == 1:
            return sets[0]
        if len({(s.firmware, s.base_sha256) for s in sets}) != 1:
            raise ManifestError("the patch manifests were written for different base images")
        shared = {}
        for field in ("prefix_spare", "module_area"):
            values = {getattr(s, field) for s in sets} - {None}
            if len(values) > 1:
                raise ManifestError(f"the patch manifests give different values of {field}")
            shared[field] = values.pop() if values else None
        return cls(name="+".join(s.name for s in sets), description=" / ".join(s.description for s in sets),
                   firmware=sets[0].firmware, base_sha256=sets[0].base_sha256,
                   patches=tuple(p for s in sets for p in s.patches), **shared)


class Component(Strict):
    name: str
    stock_stream: int
    new_stream: int
    compressor: str


class BuildReport(Strict):
    name: str
    base_sha256: str
    image_sha256: str
    components: tuple[Component, ...]
    changed_sectors: tuple[int, ...]
    boot_critical_sectors: tuple[int, ...]

"""Typed objects (Descriptor, Table, TableSet), the catalogue loader and `application_of`."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from importlib import resources as _res
from typing import TYPE_CHECKING

from mstarfw.core.containers import DEFAULT_APP_BASE
from mstarfw.core.errors import FormatError

if TYPE_CHECKING:
    from mstarfw.image.leftout import Area

SCHEMA_VERSION = 1
BASE_DELL = DEFAULT_APP_BASE  # run-time address = offset in the inflated application + this, where the file states no other (`Application.base`)


@dataclass(frozen=True)
class Descriptor:
    """One catalogue entry (a family such as `ycc_set` has `instances` > 1)."""

    id: str
    group: str
    title: str
    dtype: str
    count: int | None
    shape: tuple[int, ...] | None
    scale: float
    units: str
    dell_ram: int | None
    dell_file_offset: int | None
    what: str
    evidence: str
    tag: str
    finder: str
    robustness: str
    reference: str | None
    in_dell: bool
    instances: int = 1
    instance_labels: tuple[str, ...] = ()
    signature_hex: str | None = None  # the first bytes of the Dell table, at most 32 literal bytes (image/anchorpolicy.py)
    signature_sha256_16: str | None = None  # longer signatures: hash (16 hex) of the whole `signature_len` bytes; signature_hex is the 32-byte prefix
    signature_len: int | None = None
    validator: str | None = None
    model: str | None = None
    code_only: bool = False
    derived: bool = False
    template: bool = False

    def table_ids(self) -> list[str]:
        if self.instances <= 1:
            return [self.id]
        if self.instance_labels:
            return [f"{self.id}_{lab}" for lab in self.instance_labels]
        return [f"{self.id}_{k:02d}" for k in range(self.instances)]


@dataclass
class Table:
    """A located and decoded table. `raw` holds the stored integers (or floats), `values` the same in natural units."""

    id: str
    group: str
    title: str
    dtype: str
    shape: tuple[int, ...]
    offset: int  # file offset in the inflated application
    ram: int  # offset + base (the Dell mapping unless another base was given)
    raw: tuple
    values: tuple[float, ...]
    scale: float
    units: str
    found_by: str  # model-exact | anchored | signature | structural | derived
    confidence: str  # exact | likely | ambiguous
    note: str = ""
    xs: tuple[float, ...] | None = None  # input positions for non-uniform curves (default i/(n-1))
    reference: str | None = None
    extra: dict = field(default_factory=dict)

    @property
    def count(self) -> int:
        return len(self.values)

    def inputs(self) -> list[float]:
        if self.xs is not None:
            return list(self.xs)
        n = len(self.values)
        return [i / (n - 1) if n > 1 else 0.0 for i in range(n)]

    def matrix(self) -> list[list[float]]:
        if len(self.shape) != 2:
            raise FormatError(f"{self.id} is not a matrix")
        r, c = self.shape
        return [list(self.values[i * c:(i + 1) * c]) for i in range(r)]

    def is_curve(self) -> bool:
        return len(self.shape) == 1 and self.dtype in ("u8", "u16", "u32") and self.group in ("gamma", "tone", "hdr", "pq", "backlight") and len(self.values) >= 16


@dataclass
class TableSet:
    tables: dict[str, Table]
    missing: dict[str, str]  # descriptor/table id -> reason
    app_size: int
    base: int

    def __getitem__(self, k: str) -> Table:
        return self.tables[k]

    def __contains__(self, k: str) -> bool:
        return k in self.tables


# ----------------------------------------------------------------------------------------------------------------
# Catalogue


def load_catalogue() -> list[Descriptor]:
    raw = json.loads((_res.files("mstarfw") / "data" / "picture_tables.json").read_text())
    if raw["schema_version"] != SCHEMA_VERSION:
        raise FormatError("unsupported catalogue schema version")
    out = []
    for e in raw["tables"]:
        shape = tuple(e["shape"]) if e.get("shape") else None
        out.append(Descriptor(
            id=e["id"], group=e["group"], title=e["title"], dtype=e["dtype"], count=e.get("count"), shape=shape, scale=float(e["scale"]),
            units=e.get("units", ""), dell_ram=e.get("dell_ram"), dell_file_offset=e.get("dell_file_offset"), what=e["what"], evidence=e["evidence"],
            tag=e["tag"], finder=e["finder"], robustness=e["robustness"], reference=e.get("reference"), in_dell=bool(e.get("in_dell")),
            instances=e.get("instances", 1), instance_labels=tuple(e.get("instance_labels", ())), signature_hex=e.get("signature_hex"),
            signature_sha256_16=e.get("signature_sha256_16"), signature_len=e.get("signature_len"),
            validator=e.get("validator"), model=e.get("model"), code_only=bool(e.get("code_only")), derived=bool(e.get("derived")),
            template=bool(e.get("template"))))
    return out


# ----------------------------------------------------------------------------------------------------------------
# Getting the application out of an input file


BARE = ("nothing left out: this is an application by itself, and it does not say which firmware file it comes from. Copy-protection code "
        "in it, if any, is not recognised")


@dataclass(frozen=True)
class Application:
    """`data` is the application as it is in the file (its hash is its identity); `clean` is what the finders read."""

    data: bytes
    clean: bytes
    left_out: list[Area]
    kind: str  # 'mstar-image' or 'application-bin'
    stated_base: int | None = None  # run-time address of the first byte, as the file states it

    @property
    def none(self) -> str | None:
        """What to say when nothing was left out; None: the usual words."""
        return BARE if self.kind == "application-bin" else None

    @property
    def base(self) -> int:
        """The run-time address of the first byte; `BASE_DELL` where the file states none."""
        return BASE_DELL if self.stated_base is None else self.stated_base

    def base_note(self, given: int | None = None) -> str | None:
        """What a report says when neither the file nor the user (`given`) named that address."""
        from mstarfw.core import containers

        return containers.BASE_ASSUMED if self.stated_base is None and given is None else None


def application_for_reading(data: bytes) -> Application:
    """`application_of` with the closed areas of the application (`image.leftout`) set to zero in `clean`."""
    from mstarfw.image import identify, leftout

    app, kind, base = _application_of(data)
    areas = leftout.application(identify.unwrap(data)[0], len(app)) if kind == "mstar-image" else []
    return Application(app, leftout.blank(app, areas) if areas else app, areas, kind, base)


def application_of(data: bytes) -> tuple[bytes, str]:
    """The inflated application of `data`: a flash image, a ZIP holding one, or an already inflated application.

    Returns (application bytes, source kind: 'mstar-image' or 'application-bin'). Only the application is used, and all of it:
    a command that shows what it finds uses `application_for_reading`.
    """
    return _application_of(data)[:2]


def _application_of(data: bytes) -> tuple[bytes, str, int | None]:
    """`application_of`, and the run-time address of the first byte where the file states it."""
    from mstarfw.core import containers
    from mstarfw.image import identify, layout

    if data.startswith(identify.LFS_PREFIX):
        raise FormatError("input is a Git LFS pointer, not firmware")
    inner, _ = identify.unwrap(data)
    try:
        img = containers.parse_image(inner)
        return img.app_content, "mstar-image", containers.stated_app_base(img.desc)
    except FormatError:
        pass
    if len(inner) >= 0x100000 and inner[:4] != b"PK\x03\x04" and layout.scan(inner).descriptor_at is None:
        return inner, "application-bin", None
    raise FormatError("not an MStar flash image and too small for an inflated application")

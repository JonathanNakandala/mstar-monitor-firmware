"""Is this image a Dell UP2718Q firmware, stock or changed? Decides only the wording of `check` and `trust-map`.

Any one of: the file is listed in the UP2718Q protected-domain data; it has the layout of a listed UP2718Q image (a patched
copy, a later dump); the Dell trailer after the CRC-32 names the model (a copy whose partitions moved).
"""

from __future__ import annotations

from mstarfw import protected, protected_layout
from mstarfw.core.io import sha256
from mstarfw.image import layout as layout_mod

FAMILY = "dell-up2718q"
MODEL = "UP2718Q"


def is_up2718q(data: bytes) -> bool:
    from mstarfw.image.library import parse_trailer  # here: library imports lint, which imports this module

    if protected.ranges_for_image(sha256(data))[0] == FAMILY:
        return True
    if protected_layout.match(data)[0] == FAMILY:
        return True
    at = layout_mod.scan(data).trailer_at
    return at is not None and parse_trailer(data[at + 4:]).get("model") == MODEL

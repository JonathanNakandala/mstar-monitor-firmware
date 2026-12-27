"""Make a patched 16 MB image that keeps every stock checksum word and descriptor byte.

Only same-length edits to decompressed content. A patched application keeps the stock stream
outside a few windows (refit.py), so that few sectors differ; the CRC-32 is then forced back to its
stock value with four spare bytes of the zero gap before the stream. Otherwise (partitions, or no
such stream) the recompressed stream must be at least 4 bytes shorter than the stock stream: the
stock bytes stay in the rest of the slot (the inflater stops at the final block), so size fields and
later sectors do not move, and four of those spare bytes force the CRC-32 that covers them.
"""

import struct
import zlib
from collections.abc import Iterable

import structlog

from . import dellbase, layout, loader_emu, module, refit
from .checksums import Unsolvable, crc16_partition, crc32_boot, solve_affine
from .firmware import (
    Descriptor,
    Stream,
    app_stream,
    inflate,
    partition_stream,
    partitions,
    sha256,
)
from .manifest import BuildReport, Component, Patch, PatchSet

log = structlog.stdlib.get_logger()

# Spare bytes at the end of the zero gap before the application stream (RAM 0x2037fc), used to force
# the boot CRC-32 when the application stream has none. That nothing reads it is inferred.
PREFIX_SPARE = layout.PREFIX_LENGTH - 4


class BuildError(Exception):
    pass


def compress(data: bytes, limit: int) -> tuple[bytes, str]:
    """A raw DEFLATE stream of at most `limit` bytes: the smallest of several zlib settings."""
    best, name = None, ""
    for level, memory, strategy in ((9, 8, 0), (9, 9, 0), (9, 7, 1), (9, 8, 1), (8, 8, 0)):
        c = zlib.compressobj(level, zlib.DEFLATED, -15, memory, strategy)
        out = c.compress(data) + c.flush()
        if best is None or len(out) < len(best):
            best, name = out, f"zlib level={level} memLevel={memory} strategy={strategy}"
    if best is None or len(best) > limit:
        raise BuildError(f"stream needs {len(best or b'')} bytes, {limit} available")
    return best, name


def apply_patches(content: bytes, patches: Iterable[Patch]) -> bytes:
    original = bytes(content)  # context windows are hashes of the unpatched target
    out = bytearray(content)
    used: list[tuple[int, int]] = []
    for patch in patches:
        start, end = patch.offset, patch.offset + len(patch.replacement)
        if end > len(out):
            raise BuildError(f"patch at {start:#x} runs past the end of {patch.target}")
        if any(start < e and end > s for s, e in used):
            raise BuildError(f"patches overlap at {start:#x} in {patch.target}")
        if not patch.matches(bytes(out[start:end])):
            raise BuildError(f"expected bytes not found at {start:#x} in {patch.target}")
        if not patch.anchor_matches(original):
            raise BuildError(f"the bytes around {start:#x} in {patch.target} do not match the patch's context hash")
        out[start:end] = patch.replacement
        used.append((start, end))
    return bytes(out)


def _force(image: bytearray, at: int, value_of, target: int) -> None:
    """Set image[at:at+4] so that value_of(image) == target."""

    def evaluate(x: int) -> int:
        image[at : at + 4] = x.to_bytes(4, "little")
        return value_of(image)

    try:
        solution = solve_affine(evaluate, target)
    except Unsolvable as e:
        raise BuildError(str(e)) from e
    if evaluate(solution) != target:
        raise BuildError("CRC forcing failed")


def _spare_problem(base: bytes, start: int, spare: int, patches: Iterable[Patch]) -> str | None:
    """Why the four bytes at `spare` in the prefix at `start` cannot carry the forced CRC."""
    if any(p.offset < spare + 4 and p.offset + len(p.replacement) > spare for p in patches):
        return "a patch overlaps the CRC spare bytes"
    if any(base[start + spare : start + spare + 4]):
        return "the spare bytes in the prefix gap are not zero"
    return None


def _store_stream(image: bytearray, stream: Stream, content: bytes, label: str) -> Component:
    packed, compressor = compress(content, stream.length - 4)
    image[stream.start : stream.start + len(packed)] = packed
    return Component(
        name=label, stock_stream=stream.length, new_stream=len(packed), compressor=compressor
    )


_PAIRS: list[tuple[bytes, bytes, tuple[int, ...]]] = []  # the last few (old, new, result), by identity
_PAIRS_KEPT = 4


def changed_sectors(old: bytes, new: bytes) -> tuple[int, ...]:
    """Start of every sector of `new` that differs from `old`. Equal buffers answer at once, and the same
    two immutable `bytes` objects asked about again return the earlier answer (they cannot have changed;
    the objects are kept, so their identity cannot be reused)."""
    if old == new:
        return ()
    cache = type(old) is bytes and type(new) is bytes and len(new) >= layout.SECTOR * 16
    if cache:
        for o, n, result in _PAIRS:
            if o is old and n is new:
                return result
    result = tuple(
        a for a in range(0, len(new), layout.SECTOR)
        if old[a : a + layout.SECTOR] != new[a : a + layout.SECTOR]
    )
    if cache:
        _PAIRS.append((old, new, result))
        del _PAIRS[:-_PAIRS_KEPT]
    return result


def boot_critical(image: bytes, sectors: Iterable[int]) -> tuple[int, ...]:
    """Sectors that overlap what the loader needs in order to boot the primary slot."""
    desc = Descriptor.at(image, layout.DESCRIPTOR)
    return tuple(s for s in sectors if s < desc.end and s + layout.SECTOR > desc.prefix)


def check_module_area(area: int | None, expected: int = layout.MODULE_AREA) -> None:
    """A stub built to read a module where the stock driver cannot would hang the monitor. `expected` is the area
    the caller asks for: layout.MODULE_AREA unless it names the other of layout.MODULE_AREAS."""
    if expected not in layout.MODULE_AREAS:
        raise BuildError(f"{expected:#x} is not a module area")
    if area is None:
        return
    end = area + module.HEADER + module.MAX_BODY
    if end > layout.APP_READ_LIMIT:
        raise BuildError(f"the module at {area:#x} ends at {end:#x}: flash_read asserts from "
                         f"{layout.APP_READ_LIMIT:#x}")
    if area != expected:
        raise BuildError(f"the manifest reads a module at {area:#x}, not {expected:#x}: "
                         "rebuild the loader")


def build(base: bytes, patch_set: PatchSet, recompress: Iterable[str] = (), *,
          module_area: int = layout.MODULE_AREA) -> tuple[bytes, BuildReport]:
    """`recompress` names targets to repack even with no patch (the round-trip check). `module_area` is the area a
    loader in `patch_set` must read; the command line never passes another than the default."""
    if len(base) != layout.FLASH_SIZE:
        raise BuildError("the base must be a full 16 MB dump")
    if patch_set.firmware is None:
        if sha256(base) != patch_set.base_sha256:
            raise BuildError("the manifest was written for a different base image")
    elif why := dellbase.problem(base, patch_set.firmware):
        raise BuildError(why)
    check_module_area(patch_set.module_area, module_area)
    desc = Descriptor.at(base, layout.DESCRIPTOR)
    loader_emu.boot(base)

    by_target: dict[str, list[Patch]] = {name: [] for name in recompress}
    for patch in patch_set.patches:
        by_target.setdefault(patch.target, []).append(patch)

    image = bytearray(base)
    components: list[Component] = []
    intended_app = app_stream(base).data
    intended_partitions: dict[int, bytes] = {}
    table = partitions(base)

    for target, patches in by_target.items():
        if not target.startswith("partition:"):
            continue
        pid = int(target.split(":")[1], 16)
        if pid in layout.PROTECTED_PARTITIONS or pid not in table:
            raise BuildError(f"partition {pid:04x} is protected or absent")
        part = table[pid]
        stream = partition_stream(base, part)
        content = apply_patches(stream.data, patches)
        intended_partitions[pid] = content
        end = part.address + part.length
        components.append(_store_stream(image, stream, content, target))
        spare_at = part.address + components[-1].new_stream

        def trailer(candidate: bytearray, part=part, end=end) -> int:
            crc = crc16_partition(candidate[part.address : end - 2])
            candidate[end - 2 : end] = crc.to_bytes(2, "big")
            return crc32_boot(candidate[: layout.TRAILER_CRC_AT])

        at = layout.TRAILER_CRC_AT
        _force(image, spare_at, trailer, int.from_bytes(base[at : at + 4], "big"))

    prefix_patches = by_target.get("prefix", [])
    if prefix_patches or "app" in by_target:
        start = desc.prefix
        old_prefix = base[start : start + layout.PREFIX_LENGTH]
        new_prefix = apply_patches(old_prefix, prefix_patches)
        if new_prefix[layout.IMAGE_LENGTH_AT :][:4] != old_prefix[layout.IMAGE_LENGTH_AT :][:4]:
            raise BuildError("the image length field must not change")
        if start + layout.PREFIX_LENGTH > layout.PARTITION_TABLE >= start:
            table_at = layout.PARTITION_TABLE - start
            if any(p.offset < table_at + 0x100 and p.offset + len(p.replacement) > table_at
                   for p in prefix_patches):
                raise BuildError("the partition table must not change")
        image[start : start + layout.PREFIX_LENGTH] = new_prefix
        spare = PREFIX_SPARE if patch_set.prefix_spare is None else patch_set.prefix_spare
        problem = _spare_problem(base, start, spare, prefix_patches)
        if "app" in by_target:
            stream = app_stream(base)
            intended_app = apply_patches(stream.data, by_target["app"])
            packed = None
            if by_target["app"] and problem:
                log.warning("The whole application is recompressed", reason=problem)
            elif by_target["app"]:
                packed = refit.fit(base, stream.start, stream.length, intended_app)
            if packed is None:
                components.append(_store_stream(image, stream, intended_app, "app"))
                spare_at = stream.start + components[-1].new_stream
            else:
                image[stream.start : stream.start + len(packed)] = packed
                components.append(Component(name="app", stock_stream=stream.length,
                                            new_stream=len(packed), compressor="flashfit"))
                spare_at = start + spare
        elif problem:
            raise BuildError(problem)
        else:
            spare_at = start + spare
        _force(image, spare_at, lambda c: crc32_boot(c[desc.prefix : desc.end]), desc.crc)

    result = bytes(image)
    verify(base, result, intended_app, intended_partitions)
    sectors = changed_sectors(base, result)
    for sector in sectors:
        if reason := layout.protected_reason(sector):
            raise BuildError(f"build would change sector {sector:#x}: {reason}")
    report = BuildReport(
        name=patch_set.name,
        base_sha256=sha256(base),  # this one image: the session pins it
        image_sha256=sha256(result),
        components=tuple(components),
        changed_sectors=sectors,
        boot_critical_sectors=boot_critical(result, sectors),
    )
    log.info("Image built", patch_set=patch_set.name, changed_sectors=len(sectors),
             boot_critical_sectors=len(report.boot_critical_sectors))
    return result, report


def verify(base: bytes, image: bytes, app: bytes, parts: dict[int, bytes]) -> None:
    """Emulate the loader on the built image and compare with what was meant."""
    result = loader_emu.boot(image)
    if result.app != app:
        raise BuildError("the loader would inflate something other than the intended application")
    loader_emu.check_resources(image)
    table = partitions(image)
    for pid, content in parts.items():
        part = table[pid]
        if inflate(image[part.address : part.address + part.length])[0] != content:
            raise BuildError(f"partition {pid:04x} does not inflate to the intended content")
    for offset in (layout.DESCRIPTOR, layout.TRAILER_CRC_AT):
        if image[offset : offset + 32] != base[offset : offset + 32]:
            raise BuildError(f"stock bytes changed at {offset:#x}")
    if struct.unpack_from(">H", image, layout.PARTITION_TABLE + 12) != struct.unpack_from(
        ">H", base, layout.PARTITION_TABLE + 12
    ):
        raise BuildError("partition table changed")

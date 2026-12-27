"""`fwtool copy`: an image with one of the menu manager's two code copies, built offline.

Only the sectors the copy occupies change (the last one padded with ff); the rest of the 64 KB block
is left as it is, since the manager reads no further than the length in the header. `fwtool flash`
writes the result, with every guard of any other write.

The manager calls this code through a register, which its own lint cannot follow (firmware/loader/module_lint.json,
`body_call`): that is sound only while every body that reaches a copy has passed the slot lint. So the packed
bytes are linted here, with the hooks the build lists, and nothing is built without a pass. There is no option
that skips it.
"""

import subprocess

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import ladder, layout, slot

NAMES = ("a", "b")
LINT_NAME = "custom-menu"  # the declarations in firmware/loader/module_lint.json a body is held to


class CopyError(Exception):
    pass


class Info(BaseModel):
    """The json that build_custom.py writes next to a body."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    body_bytes: int = Field(ge=1)
    entry: int = Field(ge=0)
    interface: int
    load: int
    hooks: list[dict]  # what the body writes into stock code: the slot lint holds them against its table


def linted(packed: bytes, hooks: list[dict]) -> None:
    """Raises unless binlint's slot rules all pass on `packed`. Anything that keeps the lint from running (no
    cargo, no decompressed application, no declarations) is a refusal too."""
    try:
        from firmware.loader import lint_module  # not loaded for any other command
    except ImportError as e:
        raise CopyError(f"the slot lint could not be loaded, so no copy is built: {e}") from e
    try:
        lint_module.check(LINT_NAME, packed, hooks=hooks)
    except lint_module.ModuleLintError as e:
        raise CopyError(f"the slot lint does not pass this body, so no copy is built: {e}") from e
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as e:
        raise CopyError(f"the slot lint could not be run, so no copy is built: {type(e).__name__}: {e}") from e


def install(base: bytes, body: bytes, info_json: str, name: str, sequence: int) -> bytes:
    at = layout.CODE_COPIES[NAMES.index(name)]
    try:
        info = Info.model_validate_json(info_json)
    except ValidationError as e:
        raise CopyError(f"the info file cannot be used: {e}") from e
    if (info.body_bytes, info.load, info.interface) != (len(body), slot.FEATURE, slot.MANAGER_IF):
        raise CopyError("the info file does not describe this body (length, load address or interface)")
    if len(base) != layout.FLASH_SIZE or ladder.loader_app_id(base) != ladder.APP_ID:
        raise CopyError("--base is not a whole image of an application the manager is meant for")
    try:
        packed = slot.pack(body, ladder.APP_ID, at, sequence, entry=info.entry, interface=info.interface)
    except (ValueError, OverflowError) as e:
        raise CopyError(str(e)) from e
    if len(packed) > layout.CODE_COPY_BYTES:
        raise CopyError(f"{len(packed)} bytes do not fit the {layout.CODE_COPY_BYTES}-byte block")
    linted(packed, info.hooks)
    padded = packed.ljust(-(-len(packed) // layout.SECTOR) * layout.SECTOR, b"\xff")
    out = bytearray(base)
    out[at : at + len(padded)] = padded
    if reason := ladder.copy_problem(bytes(out[at : at + layout.CODE_COPY_BYTES]), at):
        raise CopyError(f"the built copy would not load: {reason}")
    return bytes(out)


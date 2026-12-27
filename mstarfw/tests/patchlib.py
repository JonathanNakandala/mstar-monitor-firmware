"""Helpers for the patch tests: an MST9U4-looking synthetic image and TOML patch text built from its real bytes."""

import zlib

from mstarfw import synthetic
from mstarfw.image.model import FirmwareImage

APP_OFF, STR_OFF, LEN = 100, 20, 6


def image(**kw) -> bytes:
    return synthetic.build_image(secret=b"MST9U4 synthetic boot", **kw)


def toml(data: bytes, *, name="t-patch", family="MST9U4", extra_applies="", edits=None, top="", crc=True, sha=True) -> str:
    """A valid patch for `data`: one application edit and one 0820 edit, bytes flipped with xor 0xff."""
    img = FirmwareImage.parse(data)
    app_old = img.app.content[APP_OFF:APP_OFF + LEN]
    str_old = img.part(0x820).content[STR_OFF:STR_OFF + LEN]
    flip = lambda b: bytes(x ^ 0xFF for x in b).hex()
    other = img.part(0x820).content[STR_OFF + 24:STR_OFF + 24 + LEN]  # bytes already present elsewhere: the stream stays the same size
    import hashlib
    s = f'name = "{name}"\nreason = "test patch"\nevidence = "[C]"\n{top}\n[applies-to]\nfamily = "{family}"\n{extra_applies}\n'
    if sha:
        s += f'image-sha256 = ["{hashlib.sha256(data).hexdigest()}"]\n'
    if crc:
        s += f'[applies-to.target-crc32]\n"app" = "{zlib.crc32(img.app.content):08x}"\n"0820" = "{zlib.crc32(img.part(0x820).content):08x}"\n'
    if edits is None:
        edits = [("app", f"offset = {APP_OFF}", app_old.hex(), flip(app_old)), ("0820", f"offset = {STR_OFF}", str_old.hex(), other.hex())]
    for target, where, old, new in edits:
        s += f'\n[[edit]]\ntarget = "{target}"\n{where}\nold = "{old}"\nnew = "{new}"\nevidence = "[I]"\n'
    return s

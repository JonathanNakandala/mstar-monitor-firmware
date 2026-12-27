"""Signature-family detection for `mstarfw check`: shape only, never key or signature bytes. Pure, read only.

Two families are recognised (offsets, lengths and a <=16 hex-character hash prefix are the only things reported):

* `ecdsa-p521-132`: the Dell trailer. After the trailer CRC-32 comes text (model, version, stamp, 16-bit tag) and a
  264-hex-character string, the 132-byte ECDSA P-521 signature the Dell *updater* checks over [0, trailer CRC end)
  [C for the stock UP2718Q]. The curve and hash are [I] from the length.
* `rsa2048-786`: the HP tail. The chunk header after the loader stamp holds a little-endian length L at +0x20; the file
  ends with a 256-byte RSA-2048 signature at L+4 followed by a 786-byte block that is the public key text XORed with
  the 5-byte string "mstar" (key index = offset in the block). The boot stage 2 checks it over [0, L+4) [C].
  Only the label/hex-character shape of the decoded block is tested; the key is never kept or printed.

Nothing here verifies, recomputes, forges or bypasses a signature. Any edit inside the signed range invalidates it.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from mstarfw.image import loaderstamp

ECDSA = "ecdsa-p521-132"
RSA = "rsa2048-786"
HP_SIG_LEN, HP_BLOCK_LEN = 256, 786
HP_KEY = b"mstar"
DELL_HEX_LEN = 264
_SCAN = 4096
_HEX = rb"[0-9A-Fa-f]"
_DELL_SIG = re.compile(rb"(?<!" + _HEX + rb")" + _HEX + rb"{%d}(?!" % DELL_HEX_LEN + _HEX + rb")")
_HEXSET = frozenset(b"0123456789ABCDEFabcdef")


@dataclass(frozen=True)
class SigFamily:
    family: str
    signature_at: int
    signature_len: int  # bytes
    signed_range: tuple[int, int]
    tail_len: int
    tail_sha256_16: str  # first 16 hex characters of SHA-256 of the signature region, never more
    block_at: int | None = None
    block_len: int | None = None
    loader_stamp: dict | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict:
        d = {"family": self.family, "signature_at": self.signature_at, "signature_len": self.signature_len,
             "signed_range": list(self.signed_range), "tail_len": self.tail_len, "tail_sha256_16": self.tail_sha256_16,
             "loader_stamp": self.loader_stamp, "notes": list(self.notes)}
        if self.block_at is not None:
            d.update(block_at=self.block_at, block_len=self.block_len)
        return d

    def message(self) -> str:
        a, b = self.signed_range
        stamp = f"; loader stamp at {self.loader_stamp['offset']:#x}, changelist {self.loader_stamp['changelist']}" if self.loader_stamp else ""
        if self.family == ECDSA:
            return (f"signature family {ECDSA}: a {self.signature_len}-byte ECDSA P-521 signature string at {self.signature_at:#x} "
                    f"(the Dell updater checks it) over [0, {b:#x}){stamp}. WARNING: any edit inside [0, {b:#x}) invalidates it; "
                    "it is never recomputed, bypassed or forged here")
        return (f"signature family {RSA}: a {self.signature_len}-byte RSA-2048 signature at {self.signature_at:#x} and a "
                f"{self.block_len}-byte 'mstar'-XORed key block at {self.block_at:#x} (boot stage 2 checks it) over [0, {b:#x}){stamp}. "
                f"WARNING: any edit inside [0, {b:#x}) or to the tail invalidates it; it is never recomputed, bypassed or forged here")


def _stamp(data: bytes) -> tuple[dict | None, int | None]:
    st = loaderstamp.find_loader_stamp(data)
    if st is None:
        return None, None
    return {"offset": st.offset, "changelist": st.changelist}, st.offset + loaderstamp.STAMP_LEN


def _dell(data: bytes, trailer_at: int | None, stamp: dict | None) -> SigFamily | None:
    if trailer_at is None or trailer_at + 4 > len(data):
        return None
    base = trailer_at + 4
    m = _DELL_SIG.search(data[base:base + _SCAN])
    if m is None:
        return None
    at = base + m.start()
    return SigFamily(ECDSA, at, DELL_HEX_LEN // 2, (0, base), len(data) - base, hashlib.sha256(m.group()).hexdigest()[:16],
                     loader_stamp=stamp, notes=("signature is stored as 264 hex characters",))


def _hp(data: bytes, header_at: int | None, stamp: dict | None) -> SigFamily | None:
    for h in dict.fromkeys(x for x in (header_at, 0x20000) if x is not None):
        if h + 0x24 > len(data):
            continue
        ln = int.from_bytes(data[h + 0x20:h + 0x24], "little")
        sig_at, blk_at = ln + 4, ln + 4 + HP_SIG_LEN
        if blk_at + HP_BLOCK_LEN != len(data):
            continue
        blk = bytes(b ^ HP_KEY[i % 5] for i, b in enumerate(data[blk_at:]))  # held only for the shape test
        n = blk[4:0x204]
        if not (blk[:4] == b"N = " and blk[0x204:0x20a] == b"\r\nE = " and len(n) == 512 and set(n) <= _HEXSET):
            continue
        return SigFamily(RSA, sig_at, HP_SIG_LEN, (0, sig_at), len(data) - sig_at, hashlib.sha256(data[sig_at:blk_at]).hexdigest()[:16],
                         block_at=blk_at, block_len=HP_BLOCK_LEN, loader_stamp=stamp,
                         notes=("decoded block has the N = / E = text shape", "key never kept or printed"))
    return None


def detect(data: bytes, trailer_at: int | None = None) -> SigFamily | None:
    """The signature family of an image, or None for an unsigned one (CRC-32 and sum tags only)."""
    stamp, header_at = _stamp(data)
    return _dell(data, trailer_at, stamp) or _hp(data, header_at, stamp)

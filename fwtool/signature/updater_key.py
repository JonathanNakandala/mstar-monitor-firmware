"""The signature of a Dell update file, checked the way Dell's update program checks it.

The key is a public key that every copy of that program carries; it is read from the copy you give and not kept here.
A file is the flash image [0, 0x2c2264) and a trailer of 0x260 bytes: model 16, version 16, build time 32, tag 16, and
the signature as 264 hex characters in a field of 272. It is ECDSA P-521 with SHA-512 over everything before the trailer.
"""

import hashlib

from . import ecdsa_p521 as ec

KEY_LEN = 0x1C4
TRAILER_LEN = 0x260
KEY_PREFIX = bytes.fromhex("308201c030820176")  # how the key starts: DER, with the curve written out


def read_der(buf: bytes, at: int = 0):
    """One DER TLV at buf[at:] -> (tag, value_start, value_end)."""
    tag, ln = buf[at], buf[at + 1]
    at += 2
    if ln & 0x80:
        n = ln & 0x7F
        ln = int.from_bytes(buf[at:at + n], "big")
        at += n
    return tag, at, at + ln


def children(buf, start, end):
    out = []
    while start < end:
        t, vs, ve = read_der(buf, start)
        out.append((t, vs, ve))
        start = ve
    return out


def parse_spki(der: bytes) -> dict:
    """Return the explicit EC parameters and the public point from the SPKI."""
    _, s, e = read_der(der)
    alg, bits = children(der, s, e)
    algch = children(der, alg[1], alg[2])           # OID, ECParameters
    params = children(der, algch[1][1], algch[1][2])  # version, fieldID, curve, base, order, cofactor
    fieldid = children(der, params[1][1], params[1][2])
    curve = children(der, params[2][1], params[2][2])
    pbits = der[bits[1] + 1:bits[2]]  # skip unused-bits byte
    return {
        "p": int.from_bytes(der[fieldid[1][1]:fieldid[1][2]], "big"),
        "a": int.from_bytes(der[curve[0][1]:curve[0][2]], "big"),
        "b": int.from_bytes(der[curve[1][1]:curve[1][2]], "big"),
        "base": der[params[3][1]:params[3][2]],
        "n": int.from_bytes(der[params[4][1]:params[4][2]], "big"),
        "point": pbits,
    }


def find_key(updater: bytes) -> list:
    """Every file offset where a 0x1c4-byte SPKI with explicit P-521 parameters starts (any updater build)."""
    out, at = [], updater.find(KEY_PREFIX)
    while at >= 0:
        try:
            parse_spki(updater[at:at + KEY_LEN])
            out.append(at)
        except (IndexError, ValueError):
            pass
        at = updater.find(KEY_PREFIX, at + 1)
    return out


def key_of(updater: bytes) -> bytes:
    """The public key inside Dell's update program; ValueError when there is none."""
    if not (at := find_key(updater)):
        raise ValueError("no P-521 key in this program: give Dell's MonitorFirmwareUpdateUtility for the monitor")
    return updater[at[0] : at[0] + KEY_LEN]


def _message(body: bytes) -> bytes:
    """What the updater hands to the check: the first 128 bytes of the upper-case hex SHA-512 as UTF-16."""
    return hashlib.sha512(body).hexdigest().upper().encode("utf-16-le")[:128]


def check_file(data: bytes, key: bytes) -> dict:
    """Read-only verdict for one file: status 'valid' | 'invalid' | 'absent' plus the trailer fields.

    'absent' = no Dell trailer found (too short, no printable model, or no hex signature field)."""
    info = {"size": len(data), "status": "absent", "model": "", "version": "", "built": "", "tag": "",
            "body_sha512": "", "key_sha256": hashlib.sha256(key).hexdigest()}
    if len(data) <= TRAILER_LEN:
        return info
    t = data[-TRAILER_LEN:]
    fields = [t[:0x10], t[0x10:0x20], t[0x20:0x40], t[0x40:0x50]]
    hexfield = t[0x50:0x160].split(b"\0")[0]
    printable = all(all(32 <= c < 127 for c in f.rstrip(b"\0")) for f in fields)
    try:
        sig = bytes.fromhex(hexfield.decode("ascii"))
    except ValueError:
        return info
    if not (printable and fields[0].rstrip(b"\0") and len(sig) == 132):
        return info
    info.update(model=fields[0].rstrip(b"\0").decode(), version=fields[1].rstrip(b"\0").decode(),
                built=fields[2].rstrip(b"\0").decode(), tag=fields[3].rstrip(b"\0").decode())
    body = data[:-TRAILER_LEN]
    info["body_sha512"] = hashlib.sha512(body).hexdigest()
    pub = ec.decompress(parse_spki(key)["point"])
    msg = _message(body)
    ok = ec.verify(pub, msg, int.from_bytes(sig[:66], "big"), int.from_bytes(sig[66:], "big"), "sha512")
    info["status"] = "valid" if ok else "invalid"
    return info


def split_dat(dat: bytes) -> dict:
    t = dat[-TRAILER_LEN:]
    hexfield = t[0x50:0x160].split(b"\0")[0]
    return {"body": dat[:-TRAILER_LEN], "model": t[:0x10].rstrip(b"\0"), "version": t[0x10:0x20].rstrip(b"\0"),
            "built": t[0x20:0x40].rstrip(b"\0"), "tag": t[0x40:0x50].rstrip(b"\0"), "hex": hexfield,
            "sig": bytes.fromhex(hexfield.decode())}

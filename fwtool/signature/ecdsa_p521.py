"""Pure-Python NIST P-521 ECDSA verification (big integers only; verify only)."""
import hashlib

P = (1 << 521) - 1
N = int(
    "1fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
    "a51868783bf2f966b7fcc0148f709a5d03bb5c9b8899c47aebb6fb71e91386409", 16)
A = P - 3
B = int("0051953eb9618e1c9a1f929a21a0b68540eea2da725b99b315f3b8b489918ef109e156193951ec7e937b1652c0bd3bb1bf07"
        "3573df883d2c34f1ef451fd46b503f00", 16)
GX = int("00c6858e06b70404e9cd9e3ecb662395b4429c648139053fb521f828af606b4d3dbaa14b5e77efe75928fe1dc127a2ffa8de"
         "3348b3c1856a429bf97e7e31c2e5bd66", 16)
GY = int("011839296a789a3bc0045c8a5fb42c7d1bd998f54449579b446817afbd17273e662c97ee72995ef42640c550b9013fad0761"
         "353c7086a272c24088be94769fd16650", 16)
G = (GX, GY)


def on_curve(pt) -> bool:
    x, y = pt
    return (y * y - (x * x * x + A * x + B)) % P == 0


def add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    (x1, y1), (x2, y2) = p1, p2
    if x1 == x2:
        if (y1 + y2) % P == 0:
            return None
        lam = (3 * x1 * x1 + A) * pow(2 * y1, -1, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return x3, (lam * (x1 - x3) - y1) % P


def mul(k, pt):
    r = None
    while k:
        if k & 1:
            r = add(r, pt)
        pt = add(pt, pt)
        k >>= 1
    return r


def decompress(data: bytes):
    """SEC1 point: 04||X||Y or 02/03||X (66-byte coordinates)."""
    if data[0] == 4 and len(data) == 133:
        return int.from_bytes(data[1:67], "big"), int.from_bytes(data[67:], "big")
    if data[0] in (2, 3) and len(data) == 67:
        x = int.from_bytes(data[1:], "big")
        y = pow((x ** 3 + A * x + B) % P, (P + 1) // 4, P)  # P = 3 mod 4
        if y & 1 != data[0] & 1:
            y = P - y
        return x, y
    raise ValueError("not a P-521 SEC1 point")


def verify_digest(pub, digest: bytes, r: int, s: int) -> bool:
    """ECDSA verify of an already-hashed digest (leftmost 521 bits of the hash as per FIPS 186)."""
    if not (0 < r < N and 0 < s < N):
        return False
    e = int.from_bytes(digest, "big")
    excess = len(digest) * 8 - N.bit_length()
    if excess > 0:
        e >>= excess
    w = pow(s, -1, N)
    pt = add(mul(e * w % N, G), mul(r * w % N, pub))
    return pt is not None and pt[0] % N == r


def verify(pub, message: bytes, r: int, s: int, hash_name: str = "sha512") -> bool:
    return verify_digest(pub, hashlib.new(hash_name, message).digest(), r, s)

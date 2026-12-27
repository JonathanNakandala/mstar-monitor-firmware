"""The hand-kept data file `stock/api.toml`: loading, entry conversion and the image fingerprint check."""
from __future__ import annotations

import hashlib
import re
import tomllib
from pathlib import Path

API = Path(__file__).resolve().parent / "stock" / "api.toml"
CONFIDENCE = {"exercised", "read-high", "read-medium"}
PARAM = re.compile(r"(const )?(struct stock_\w+|void|u?int(8|16|32)_t) (\*)?[a-z_][a-z0-9_]*")


class WrongImageError(RuntimeError):
    """The linked-for image is not the build the addresses were established on."""


def load(path: Path = API) -> dict:
    return tomllib.loads(path.read_text())


def image_sha256(data: dict | None = None) -> str:
    return (data or load())["image"]["sha256"]


def check_image(image: bytes, data: dict | None = None) -> str:
    """Refuse unless `image` (the decompressed application) is the one of api.toml. Returns its sha256."""
    want = (data or load())["image"]
    got = hashlib.sha256(image).hexdigest()
    if got != want["sha256"] or len(image) != want["size"]:
        raise WrongImageError(f"stock addresses are for {want['name']} (sha256 {want['sha256'][:16]}..., {want['size']} bytes), "
                              f"not this image ({got[:16]}..., {len(image)} bytes); refusing to link")
    return got


def words(text: str) -> set[str]:
    return set(re.findall(r"[A-Za-z_]\w{3,}", text))


def entries(data: dict, foreign) -> list[dict]:
    """The entries of the file. `foreign(word)` says whether a word looks like a name of the maker; no entry may hold one."""
    out = []
    base, end = data["image"]["base"], data["image"]["base"] + data["image"]["size"]
    for kind in ("function", "data"):
        for raw in data.get(kind, []):
            name = raw["name"]
            bad = sorted(w for w in words(" ".join([name, raw["evidence"], *raw.get("params", [])])) if foreign(w))
            if bad or not re.fullmatch(r"[a-z][a-z0-9_]*", name):
                raise SystemExit(f"api.toml {name}: not this project's own wording: {bad or name}")
            if raw["confidence"] not in CONFIDENCE or not raw["evidence"].strip():
                raise SystemExit(f"api.toml {name}: needs a confidence of {sorted(CONFIDENCE)} and evidence")
            e = {"name": name, "addr": raw["address"], "kind": "func" if kind == "function" else "data", "conf": raw["confidence"],
                 "size": raw.get("size", 0), "evidence": raw["evidence"], "curated_api": True}
            if kind == "function":
                if not base <= raw["address"] < end:
                    raise SystemExit(f"api.toml {name}: address outside the image")
                if not all(PARAM.fullmatch(p) for p in raw["params"]) or len(raw["params"]) > 6:
                    raise SystemExit(f"api.toml {name}: parameter not in the supported form (at most six)")
                e |= {"ret": raw["ret"], "params": raw["params"]}
            else:
                e |= {"ctype": raw["type"], "dim": raw.get("dim", "")}
            out.append(e)
    names = [e["name"] for e in out]
    addrs = [e["addr"] for e in out]
    if len(set(names)) != len(names) or len(set(addrs)) != len(addrs):
        raise SystemExit("api.toml: a name or an address appears twice")
    return out


def type_defs(data: dict) -> list[str]:
    return [t["c"].strip("\n") for t in data.get("type", [])]

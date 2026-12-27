"""Discover the Unicode of the KTC / GP27U menu glyphs (needs Pillow, numpy and, for the references, system fonts).

The menu text of these firmwares is glyph indices into one 12x18 store; the Latin letters are read by eye (`menutext.PAGE0`)
and the CJK glyphs have no code point. Three kinds of evidence recover them, each recorded per glyph:

* visual: the glyph's picture against rendered candidates (`cjkrefs`), restricted to the scripts of the language columns the
  glyph is used in, with a small prior for characters the Dell image's own zh / ja menu text uses; score = cosine of the
  blurred 16x16 ink-box pictures minus an aspect-ratio penalty;
* aligned text: a KTC string whose English equals a Dell English string and whose glyph count equals the length of the Dell
  zh (or ja) translation gives one vote per position;
* dictionary text: a KTC string of n glyphs matches a window of n characters of any Dell zh / ja string when every glyph's
  visual shortlist contains the window's character at that position; unique windows vote fully, ambiguous ones share a vote.

Decision per glyph: `[C]` = a text candidate that is also in the visual top-3 (two independent sources agree);
`[I]` = text evidence with a weaker visual match, or a visual match alone above a score and margin threshold; anything else
stays unmapped (ambiguous or conflicting). Nothing here is read from code; the confidence tags say how it was derived.
"""

from __future__ import annotations

import collections
import re

import numpy as np

from mstarfw.formats import cjkrefs, menutext
from mstarfw.formats.cjkmap import bitmap_hash, bitmap_key, store_fingerprint
from mstarfw.formats.fontformats import code_map

SHORTLIST = 12
ASPECT_PENALTY = 0.4
BONUS_DELL, BONUS_COMMON = 0.05, 0.02
VISUAL_ONLY_SCORE, VISUAL_ONLY_MARGIN = 0.70, 0.03
TEXT_VISUAL_MIN = 0.45  # a text candidate must look at least this much like the glyph to be accepted at all

COLUMN_SCRIPTS = {"zh-Hans": ("gb", "punct"), "zh-Hant": ("big5", "gb", "punct"), "ko": ("hangul", "hanja_ks", "punct"),
                  "ja": ("jis", "kana", "punct")}
LATIN_SCRIPTS = ("latin", "cyrillic", "punct")
ALL_SCRIPTS = ("gb", "big5", "hangul", "hanja_ks", "jis", "kana", "punct")


def rows_array(rows: list[int]) -> np.ndarray:
    return np.array([[(r >> (menutext.WIDTH - 1 - x)) & 1 for x in range(menutext.WIDTH)] for r in rows], np.float32)


def usage(decoded: dict) -> tuple[dict[int, set[int]], dict[int, str]]:
    """glyph -> columns that use it; column -> label (the most common label of its entries)."""
    cols: dict[int, set[int]] = collections.defaultdict(set)
    labels: dict[int, list[str]] = collections.defaultdict(list)
    for t in decoded["tables"]:
        for e in t["languages"]:
            labels[e["index"]].append(e["language"])
            for s in e["glyphs"]:
                for g in s:
                    cols[g].add(e["index"])
    return cols, {c: max(set(v), key=lambda x: (v.count(x), x)) for c, v in labels.items()}


def corpus_of(dell_strings) -> dict[str, list[str]]:
    """{'en','zh','ja'} -> literal texts (spaces removed for zh / ja) from a Dell `StringSet`."""
    out: dict[str, list[str]] = {"en": [], "zh": [], "ja": []}
    g = dell_strings.groups[0]
    for name in out:
        li = g.langs.index(name)
        for sid in range(g.count()):
            out[name].append(g.resolve(li, sid))
    return out


def _norm_en(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


class Matcher:
    def __init__(self, pool: cjkrefs.Pool, sets: dict[str, set[int]], dell_chars: set[int]) -> None:
        self.X, self.cps, self.asp = pool.arrays()
        self.mask = {k: np.isin(self.cps, list(v)) for k, v in sets.items()}
        common = sets["gb1"] | sets["jis1"] | sets["hangul"] | sets["kana"] | sets["punct"] | sets["latin"] | sets["cyrillic"]
        self.bonus = np.where(np.isin(self.cps, list(dell_chars)), BONUS_DELL, np.where(np.isin(self.cps, list(common)), BONUS_COMMON, 0.0))
        self._allow: dict[tuple, np.ndarray] = {}

    def allowed(self, scripts: tuple[str, ...]) -> np.ndarray:
        if scripts not in self._allow:
            m = np.zeros(len(self.cps), bool)
            for s in scripts:
                m |= self.mask[s]
            self._allow[scripts] = np.nonzero(m)[0]
        return self._allow[scripts]

    def rank(self, f, scripts: tuple[str, ...], k: int = SHORTLIST) -> list[tuple[int, float]]:
        idx = self.allowed(scripts)
        s = self.X[idx] @ f[0] - ASPECT_PENALTY * np.abs(np.log(self.asp[idx] / f[1])) + self.bonus[idx]
        out: list[tuple[int, float]] = []
        seen: set[int] = set()
        for j in np.argsort(-s):
            c = int(self.cps[idx[j]])
            if c not in seen:
                seen.add(c)
                out.append((c, float(s[j])))
                if len(out) >= k:
                    break
        return out


def scripts_for(cols: set[int], labels: dict[int, str], glyph: int = 0) -> tuple[str, ...]:
    """Script sets a glyph may belong to. Column labels are guesses [I] and a Latin-labelled column can hold CJK text on some
    pages, so a glyph above the Latin page 0 (index >= 0xA0) is allowed every script whatever its columns' labels say."""
    out: list[str] = []
    for c in sorted(cols):
        lab = labels.get(c, "")
        if lab in COLUMN_SCRIPTS:
            out += COLUMN_SCRIPTS[lab]
        elif lab == "latin-ext":
            out += LATIN_SCRIPTS
        else:
            out += ALL_SCRIPTS + LATIN_SCRIPTS if glyph >= 0xA0 else LATIN_SCRIPTS
    return tuple(dict.fromkeys(out)) or LATIN_SCRIPTS


def aligned_votes(decoded: dict, corpus: dict[str, list[str]]) -> dict[int, collections.Counter]:
    """Votes from KTC strings whose English equals a Dell English string and whose glyph count equals the translation length."""
    en = collections.defaultdict(list)
    for sid, t in enumerate(corpus["en"]):
        if _norm_en(t):
            en[_norm_en(t)].append(sid)
    votes: dict[int, collections.Counter] = collections.defaultdict(collections.Counter)
    for t in decoded["tables"]:
        ents = {e["index"]: e for e in t["languages"]}
        if 0 not in ents:
            continue
        for i, s in enumerate(ents[0]["strings"]):
            for col, lang in ((c, {"zh-Hans": "zh", "ja": "ja"}.get(e["language"])) for c, e in ents.items()):
                if lang is None or i >= len(ents[col]["glyphs"]) or _norm_en(s) not in en:
                    continue
                gl = ents[col]["glyphs"][i]
                for sid in en[_norm_en(s)]:
                    txt = corpus[lang][sid].replace(" ", "")
                    if len(txt) == len(gl):
                        for g, ch in zip(gl, txt):
                            if g not in menutext.PAGE0:
                                votes[g][ord(ch)] += 1
    return votes


def dictionary_votes(decoded: dict, corpus: dict[str, list[str]], short: dict[int, list[tuple[int, float]]]) -> dict[int, collections.Counter]:
    """Votes from windows of Dell zh / ja text that fit a glyph string through the visual shortlists."""
    cand = {g: {c for c, _ in v} for g, v in short.items()}
    texts = {"zh": [t.replace(" ", "") for t in corpus["zh"] if t.strip()], "ja": [t.replace(" ", "") for t in corpus["ja"] if t.strip()]}
    votes: dict[int, collections.Counter] = collections.defaultdict(collections.Counter)
    for t in decoded["tables"]:
        for e in t["languages"]:
            langs = {"zh-Hans": ["zh"], "zh-Hant": ["zh", "ja"], "ja": ["ja"]}.get(e["language"], [])
            for gl in e["glyphs"]:
                n = len(gl)
                if n < 2 or not any(g in cand for g in gl):
                    continue
                hits: set[str] = set()
                for lang in langs:
                    for tx in texts[lang]:
                        for o in range(len(tx) - n + 1):
                            w = tx[o : o + n]
                            if all((ord(ch) in cand[g]) if g in cand else (menutext.PAGE0.get(g) == ch) for g, ch in zip(gl, w)):
                                hits.add(w)
                for w in hits:
                    for g, ch in zip(gl, w):
                        if g in cand:
                            votes[g][ord(ch)] += 1.0 / len(hits)
    return votes


def decide(glyph: int, short: list[tuple[int, float]], av: collections.Counter, dv: collections.Counter) -> dict | None:
    """The record for one glyph (see the module note), or None when nothing reaches a tag. Text votes only count for
    characters in the glyph's visual shortlist, which drops votes from misaligned strings."""
    score = dict(short)
    rank = {c: i for i, (c, _) in enumerate(short)}
    tv = collections.Counter({c: n for c, n in (collections.Counter(av) + collections.Counter(dv)).items() if c in score})
    top, margin = short[0], (short[0][1] - short[1][1] if len(short) > 1 else 1.0)
    base = {"alts": [[c, round(s, 3)] for c, s in short[:3]], "margin": round(margin, 3)}
    visual_ok = top[1] >= VISUAL_ONLY_SCORE and margin >= VISUAL_ONLY_MARGIN
    if tv:
        (cp, n), *rest = tv.most_common(2)
        if rest and rest[0][1] >= 0.8 * n:
            return {**base, "status": "ambiguous-text", "cp": None}
        if rank[cp] < 3:
            return {**base, "cp": cp, "conf": "[C]", "method": "text+visual", "score": round(score[cp], 3), "votes": round(n, 2)}
        if visual_ok:  # the picture is clear and disagrees with the text: believe the picture, keep the disagreement visible
            return {**base, "cp": top[0], "conf": "[I]", "method": "visual", "score": round(top[1], 3), "votes": 0, "text_disagrees": cp}
        if score[cp] >= TEXT_VISUAL_MIN and top[1] < 0.6:
            return {**base, "cp": cp, "conf": "[I]", "method": "text", "score": round(score[cp], 3), "votes": round(n, 2)}
        return {**base, "status": "conflict", "cp": None}
    if visual_ok:
        return {**base, "cp": top[0], "conf": "[I]", "method": "visual", "score": round(top[1], 3), "votes": 0}
    return {**base, "status": "ambiguous", "cp": None}


class _Store:
    """One application's decoded glyph store; glyphs are identified across stores by their bitmap (`uid`)."""

    def __init__(self, name: str, app: bytes, base: int = menutext.BASE) -> None:
        self.name, self.decoded = name, menutext.decode_tables(app, base)
        self.font = self.decoded["font"]
        self.cols, self.labels = usage(self.decoded)
        self.uid = {g: bitmap_key(self.font, g) for g in self.cols}


def discover_stores(apps: dict[str, bytes], dell_strings, tnof: dict, sets: dict[str, set[int]] | None = None,
                    pool: cjkrefs.Pool | None = None, progress=lambda msg: None, prior_fonts: dict | None = None,
                    bases: dict[str, int] | None = None) -> dict[str, dict]:
    """Run all three evidence kinds over the glyph stores of several applications together (identical bitmaps are one glyph,
    so the text evidence of one firmware helps the other). Returns {store name: data-file entry (see `cjkmap`)}.
    `bases`: the run-time address of each application's first byte."""
    stores = [_Store(n, a, (bases or {}).get(n, menutext.BASE)) for n, a in apps.items()]
    corpus = corpus_of(dell_strings)
    sets = sets or cjkrefs.charsets()
    dell_chars = {ord(c) for lang in ("zh", "ja") for t in corpus[lang] for c in t if ord(c) > 0x2E7F}
    for f in (prior_fonts or {}).values():  # fonts built for other menus (LG ko / ja / zh): the characters a menu needs
        dell_chars |= {c for c in code_map(f) if c > 0x2E7F}
    if pool is None:
        progress("rendering reference glyphs")
        pool = cjkrefs.build_pool(set().union(*sets.values()) | dell_chars, tnof)
    m = Matcher(pool, sets, dell_chars)
    scripts: dict[bytes, list[str]] = collections.defaultdict(list)
    sample: dict[bytes, tuple[_Store, int]] = {}
    for st in stores:
        for g, u in st.uid.items():
            if g not in menutext.PAGE0:
                scripts[u] += scripts_for(st.cols[g], st.labels, g)
                sample.setdefault(u, (st, g))
    progress(f"matching {len(scripts)} distinct glyph pictures")
    short: dict[bytes, list[tuple[int, float]]] = {}
    for u, (st, g) in sample.items():
        f = cjkrefs.feature(rows_array(st.font.glyph(g)[1]))
        if f is not None:
            short[u] = m.rank(f, tuple(dict.fromkeys(scripts[u])))
    av: dict[bytes, collections.Counter] = collections.defaultdict(collections.Counter)
    dv: dict[bytes, collections.Counter] = collections.defaultdict(collections.Counter)
    for st in stores:
        local = {g: short[u] for g, u in st.uid.items() if u in short}
        for votes, acc in ((aligned_votes(st.decoded, corpus), av), (dictionary_votes(st.decoded, corpus, local), dv)):
            for g, c in votes.items():
                acc[st.uid[g]].update(c)
    recs = {u: decide(0, short[u], av.get(u, collections.Counter()), dv.get(u, collections.Counter())) for u in short}
    out = {}
    for st in stores:
        mapped: dict[str, dict] = {}
        unmapped: dict[str, dict] = {}
        for g in sorted(st.cols):
            u = st.uid[g]
            if g in menutext.PAGE0 or u not in recs:
                continue
            rec = dict(recs[u], cols=sorted(st.cols[g]), h=bitmap_hash(st.font, g))
            (mapped if rec.get("cp") else unmapped)[hex(g)] = rec
        latin = {}
        for g, ch in menutext.PAGE0.items():
            if g in st.cols and (f := cjkrefs.feature(rows_array(st.font.glyph(g)[1]))) is not None:
                ok = any(chr(c) == ch for c, _ in m.rank(f, LATIN_SCRIPTS, 8)[:5])
                latin[hex(g)] = {"cp": ord(ch), "conf": "[C]" if ok else "[I]", "method": "page0+visual" if ok else "page0", "h": bitmap_hash(st.font, g)}
        out[st.name] = {"glyphs": st.font.count, "fingerprint": store_fingerprint(st.font), "map": mapped, "unmapped": unmapped, "latin": latin,
                        "references": pool.faces_used, "used_glyphs": len(st.cols), "text_votes": {"aligned": len(av), "dictionary": len(dv)}}
    return out

"""Interchange formats for string catalogues: JSON, CSV, TSV, gettext PO/POT and XLIFF 1.2 / 2.0. Standard library only.

A `Catalog` is a table: one row per string key, one column per language. A key is the string id ("42"), or
"<container>:<id>" when an image has several string containers. A cell is the text, or None when the language has no
text of its own for that id (it is empty in the export and means "leave unchanged" on import). An explicit empty
string survives only in JSON; the other formats cannot tell it from "no value", which is harmless because the stock
data has exactly one empty string per language (id 0) and it is never changed.

Primary formats and why (see report): PO for translators (one catalogue per language, msgctxt = id, msgid = the reference
language), CSV for a one-sheet view of all languages, JSON as the lossless machine format.
No input is trusted: parsers raise FormatError, never execute anything, and cap their size.
"""

from __future__ import annotations

import csv
import io
import json
import re

from mstarfw.core.errors import FormatError

from mstarfw.formats.stringcatalog import Catalog, merge  # noqa: F401
from mstarfw.formats.stringxliff import XLIFF12_NS, XLIFF20_NS, from_xliff, to_xliff  # noqa: F401

MAX_TEXT = 64 * 1024 * 1024
JSON_TAG = "mstarfw-strings-1"
FORMATS = ("po", "pot", "csv", "tsv", "json", "xliff", "xliff2")
PER_LANGUAGE = ("po", "pot", "xliff", "xliff2")  # one file per language



# ---- JSON ---------------------------------------------------------------------------------------------------


def to_json(c: Catalog) -> str:
    doc = {"format": JSON_TAG, "source": c.source, "languages": c.languages,
           "strings": {k: {lang: c.values[k].get(lang) for lang in c.languages if lang in c.values[k]} for k in c.keys}}
    return json.dumps(doc, ensure_ascii=False, indent=1) + "\n"


def from_json(text: str) -> Catalog:
    try:
        doc = json.loads(text)
    except ValueError as e:
        raise FormatError(f"not JSON: {e}") from e
    if not isinstance(doc, dict) or doc.get("format") != JSON_TAG or not isinstance(doc.get("strings"), dict):
        raise FormatError(f"not an {JSON_TAG} document")
    c = Catalog([str(x) for x in doc.get("languages", [])], source=str(doc.get("source", "")))
    for k, row in doc["strings"].items():
        if not isinstance(row, dict):
            raise FormatError(f"string {k}: expected an object of language -> text")
        c.keys.append(str(k))
        c.values[str(k)] = {}
        for lang, v in row.items():
            if v is not None and not isinstance(v, str):
                raise FormatError(f"string {k}/{lang}: text must be a string or null")
            c.set(str(k), str(lang), v)
    return c


# ---- CSV / TSV ----------------------------------------------------------------------------------------------


def to_csv(c: Catalog, delimiter: str = ",") -> str:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, delimiter=delimiter, lineterminator="\n")
    w.writerow(["id", *c.languages])
    for k in c.keys:
        w.writerow([k, *[c.get(k, lang) or "" for lang in c.languages]])
    return buf.getvalue()


def from_csv(text: str, delimiter: str = ",") -> Catalog:
    text = text.lstrip("﻿")
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    if not rows or not rows[0] or rows[0][0].strip().lower() != "id":
        raise FormatError("a CSV/TSV catalogue needs a header row starting with 'id'")
    head = [h.strip() for h in rows[0][1:]]
    if len(set(head)) != len(head) or any(not h for h in head):
        raise FormatError("duplicate or empty language column names")
    c = Catalog(list(head))
    for n, r in enumerate(rows[1:], 2):
        if not r or all(not x for x in r):
            continue
        key = r[0].strip()
        if not key:
            raise FormatError(f"row {n}: empty id")
        if key in c.values:
            c.warnings.append(f"row {n}: id {key} appears twice; the later row wins")
        else:
            c.keys.append(key)
        c.values[key] = {lang: (r[i + 1] if i + 1 < len(r) and r[i + 1] != "" else None) for i, lang in enumerate(head)}
    return c


# ---- gettext PO / POT ---------------------------------------------------------------------------------------

_PO_ESC = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t", "\r": "\\r", "\b": "\\b", "\f": "\\f", "\a": "\\a", "\v": "\\v"}
_PO_UNESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "a": "\a", "v": "\v", '"': '"', "\\": "\\", "'": "'", "?": "?"}


def _po_quote(s: str) -> str:
    out = []
    for ch in s:
        if ch in _PO_ESC:
            out.append(_PO_ESC[ch])
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _po_unquote(tok: str) -> str:
    if len(tok) < 2 or tok[0] != '"' or tok[-1] != '"':
        raise FormatError(f"PO: expected a quoted string, got {tok[:30]!r}")
    s, out, i = tok[1:-1], [], 0
    while i < len(s):
        ch = s[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        i += 1
        if i >= len(s):
            raise FormatError("PO: dangling backslash")
        e = s[i]
        if e in _PO_UNESC:
            out.append(_PO_UNESC[e])
            i += 1
        elif e == "x":
            m = re.match(r"[0-9a-fA-F]{1,2}", s[i + 1 :])
            if not m:
                raise FormatError("PO: bad \\x escape")
            out.append(chr(int(m.group(), 16)))
            i += 1 + len(m.group())
        elif e in "01234567":
            m = re.match(r"[0-7]{1,3}", s[i:])
            out.append(chr(int(m.group(), 8)))
            i += len(m.group())
        else:
            raise FormatError(f"PO: unknown escape \\{e}")
    return "".join(out)


def to_po(c: Catalog, lang: str | None, template: bool = False) -> str:
    """One catalogue for `lang`. msgctxt is the string key, msgid the reference text, msgstr the translation.
    `template` (POT) leaves every msgstr empty. Cells without a value of their own are exported with an empty msgstr."""
    head = ["Project-Id-Version: mstarfw strings", "MIME-Version: 1.0", "Content-Type: text/plain; charset=UTF-8",
            "Content-Transfer-Encoding: 8bit"]
    if lang and not template:
        head.insert(1, f"Language: {lang}")
    out = ["# String catalogue exported by mstarfw. msgctxt is the string id; do not edit it.", 'msgid ""', 'msgstr ""']
    out += [_po_quote(h + "\n") for h in head]
    for k in c.keys:
        ref = c.reference.get(k)
        if ref is None:
            ref = (c.get(k, c.source) if c.source else None) or ""
        val = "" if template or lang is None else (c.get(k, lang) or "")
        out += ["", f"msgctxt {_po_quote(k)}", f"msgid {_po_quote(ref)}", f"msgstr {_po_quote(val)}"]
    return "\n".join(out) + "\n"


def from_po(text: str) -> Catalog:
    """Parse one PO file: msgctxt = key, msgstr = text. `#, fuzzy` entries and empty msgstr are ignored (with a warning
    for fuzzy ones). The language comes from the `Language:` header."""
    if len(text) > MAX_TEXT:
        raise FormatError("PO file too large")
    entries: list[dict] = []
    cur: dict | None = None
    field_name: str | None = None
    for n, raw in enumerate(text.lstrip("﻿").splitlines(), 1):
        line = raw.strip()
        if not line:
            cur, field_name = None, None
            continue
        if line.startswith("#"):
            if cur is None:
                cur = {"fuzzy": False}
                entries.append(cur)
            if line.startswith("#,") and "fuzzy" in line:
                cur["fuzzy"] = True
            continue
        if cur is None:
            cur = {"fuzzy": False}
            entries.append(cur)
        m = re.match(r"(msgctxt|msgid|msgstr)\s+(\".*\")$", line)
        if m:
            field_name = m.group(1)
            if field_name in cur and field_name != "msgctxt":
                # a new entry started without a blank line
                cur = {"fuzzy": False}
                entries.append(cur)
            elif field_name == "msgctxt" and ("msgid" in cur or "msgstr" in cur):
                cur = {"fuzzy": False}
                entries.append(cur)
            cur[field_name] = _po_unquote(m.group(2))
        elif line.startswith('"') and field_name and field_name in cur:
            cur[field_name] += _po_unquote(line)
        elif line.startswith("msgid_plural") or line.startswith("msgstr["):
            raise FormatError(f"PO line {n}: plural forms are not used by string catalogues")
        else:
            raise FormatError(f"PO line {n}: cannot parse {line[:40]!r}")
    lang = ""
    c = Catalog([])
    for e in entries:
        if "msgid" not in e:
            continue
        if "msgctxt" not in e and e["msgid"] == "":
            for hl in e.get("msgstr", "").splitlines():
                if hl.lower().startswith("language:"):
                    lang = hl.split(":", 1)[1].strip()
            continue
        key = e.get("msgctxt", e["msgid"])
        c.reference.setdefault(key, e["msgid"])
        if e["fuzzy"]:
            c.warnings.append(f"id {key}: marked fuzzy in the PO file; ignored")
            continue
        if not lang:
            raise FormatError("PO file has no 'Language:' header, so the target language is unknown")
        s = e.get("msgstr", "")
        if key not in c.values:
            c.keys.append(key)
            c.values[key] = {}
        c.set(key, lang, s if s != "" else None)
    if lang and lang not in c.languages:
        c.languages.append(lang)
    return c



# ---- dispatch -----------------------------------------------------------------------------------------------


def sniff(text: str, name: str = "") -> str:
    """Format name from a file name, else from the content."""
    n = name.lower()
    for ext, fmt in ((".po", "po"), (".pot", "pot"), (".csv", "csv"), (".tsv", "tsv"), (".json", "json"), (".xlf", "xliff"), (".xliff", "xliff")):
        if n.endswith(ext):
            fmt = "xliff" if fmt == "xliff" else fmt
            break
    else:
        t = text.lstrip("﻿").lstrip()
        if t.startswith("{"):
            return "json"
        if t.startswith("<"):
            fmt = "xliff"
        elif t.startswith("#") or t.startswith("msg"):
            return "po"
        elif t.split("\n", 1)[0].count("\t"):
            return "tsv"
        else:
            return "csv"
    return fmt


def loads(text: str, fmt: str) -> Catalog:
    if fmt in ("po", "pot"):
        return from_po(text)
    if fmt == "csv":
        return from_csv(text)
    if fmt == "tsv":
        return from_csv(text, "\t")
    if fmt == "json":
        return from_json(text)
    if fmt in ("xliff", "xliff2"):
        return from_xliff(text)
    raise FormatError(f"unknown format {fmt!r}")


def dumps(c: Catalog, fmt: str, lang: str | None = None) -> str:
    """One file's text. PO/POT/XLIFF need `lang`."""
    if fmt == "json":
        return to_json(c)
    if fmt == "csv":
        return to_csv(c)
    if fmt == "tsv":
        return to_csv(c, "\t")
    if fmt in PER_LANGUAGE and lang is None and fmt != "pot":
        raise FormatError(f"{fmt} holds one language: give a language")
    if fmt == "po":
        return to_po(c, lang)
    if fmt == "pot":
        return to_po(c, None, template=True)
    return to_xliff(c, lang, "1.2" if fmt == "xliff" else "2.0")

"""XLIFF 1.2 and 2.0 reading and writing for string catalogues (standard library only)."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from mstarfw.core.errors import FormatError

from mstarfw.formats.stringcatalog import Catalog

XLIFF12_NS = "urn:oasis:names:tc:xliff:document:1.2"
XLIFF20_NS = "urn:oasis:names:tc:xliff:document:2.0"
MAX_TEXT = 64 * 1024 * 1024


def _xml_unsafe(s: str) -> bool:
    return any((ord(ch) < 0x20 and ch not in "\t\n") or ord(ch) in (0x0D, 0xFFFE, 0xFFFF) or 0xD800 <= ord(ch) <= 0xDFFF for ch in s)


def to_xliff(c: Catalog, lang: str, version: str = "1.2", warnings: list[str] | None = None) -> str:
    """One XLIFF document for `lang`. Strings with control characters cannot be written in XML 1.0 and are skipped
    (listed in `warnings`)."""
    warnings = warnings if warnings is not None else c.warnings
    src = c.source or "und"
    if version == "1.2":
        ns = XLIFF12_NS
        root = ET.Element("xliff", {"version": "1.2", "xmlns": ns})
        f = ET.SubElement(root, "file", {"original": "mstarfw", "source-language": src, "target-language": lang, "datatype": "plaintext"})
        body = ET.SubElement(f, "body")
    else:
        ns = XLIFF20_NS
        root = ET.Element("xliff", {"version": "2.0", "xmlns": ns, "srcLang": src, "trgLang": lang})
        body = ET.SubElement(root, "file", {"id": "f1"})
    for k in c.keys:
        ref = c.reference.get(k)
        if ref is None:
            ref = (c.get(k, c.source) if c.source else None) or ""
        val = c.get(k, lang) or ""
        if _xml_unsafe(ref) or _xml_unsafe(val):
            warnings.append(f"id {k}: contains control characters that XML 1.0 cannot carry; not exported to XLIFF")
            continue
        if version == "1.2":
            u = ET.SubElement(body, "trans-unit", {"id": k, "{http://www.w3.org/XML/1998/namespace}space": "preserve"})
            ET.SubElement(u, "source").text = ref
            t = ET.SubElement(u, "target")
            t.text = val
            if not val:
                t.set("state", "new")
        else:
            u = ET.SubElement(body, "unit", {"id": k})
            seg = ET.SubElement(u, "segment", {"state": "translated" if val else "initial"})
            ET.SubElement(seg, "source", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"}).text = ref
            ET.SubElement(seg, "target", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"}).text = val
    ET.register_namespace("", ns)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def from_xliff(text: str) -> Catalog:
    if len(text) > MAX_TEXT:
        raise FormatError("XLIFF file too large")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise FormatError("XLIFF with a DOCTYPE or entity declaration is refused")
    try:
        root = ET.fromstring(text.lstrip("﻿").encode("utf-8"))
    except ET.ParseError as e:
        raise FormatError(f"not XML: {e}") from e
    tag = root.tag
    if tag == f"{{{XLIFF12_NS}}}xliff":
        ns, unit = XLIFF12_NS, "trans-unit"
    elif tag == f"{{{XLIFF20_NS}}}xliff":
        ns, unit = XLIFF20_NS, "unit"
    else:
        raise FormatError("not an XLIFF 1.2 or 2.0 document")
    c = Catalog([])
    for f in root.iter(f"{{{ns}}}file"):
        lang = f.get("target-language") or root.get("trgLang") or ""
        src = f.get("source-language") or root.get("srcLang") or ""
        c.source = c.source or src
        if not lang:
            raise FormatError("XLIFF has no target language")
        if lang not in c.languages:
            c.languages.append(lang)
        for u in f.iter(f"{{{ns}}}{unit}"):
            key = u.get("id")
            if not key:
                raise FormatError("XLIFF unit without an id")
            s_el, t_el = u.find(f".//{{{ns}}}source"), u.find(f".//{{{ns}}}target")
            if s_el is not None:
                c.reference.setdefault(key, "".join(s_el.itertext()))
            val = "".join(t_el.itertext()) if t_el is not None else ""
            c.set(key, lang, val if val != "" else None)
    return c

"""The string catalogue table: one row per key, one column per language (see `stringformats`)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Catalog:
    languages: list[str]
    keys: list[str] = field(default_factory=list)
    values: dict[str, dict[str, str | None]] = field(default_factory=dict)
    source: str = ""  # reference language (msgid / XLIFF source)
    reference: dict[str, str] = field(default_factory=dict)  # key -> reference text
    warnings: list[str] = field(default_factory=list)

    def set(self, key: str, lang: str, text: str | None) -> None:
        if key not in self.values:
            self.keys.append(key)
            self.values[key] = {}
        self.values[key][lang] = text
        if lang not in self.languages:
            self.languages.append(lang)

    def get(self, key: str, lang: str) -> str | None:
        return self.values.get(key, {}).get(lang)


def merge(catalogs: list[Catalog]) -> Catalog:
    """Union of several catalogues (e.g. one PO per language). Later values win; conflicts are warned about."""
    out = Catalog([])
    for c in catalogs:
        out.warnings += c.warnings
        out.source = out.source or c.source
        for k in c.keys:
            for lang in c.languages:
                v = c.values.get(k, {}).get(lang)
                if lang not in c.values.get(k, {}):
                    continue
                old = out.get(k, lang)
                if old is not None and v is not None and old != v:
                    out.warnings.append(f"id {k}, language {lang}: two input files disagree; the later one is used")
                out.set(k, lang, v if v is not None or old is None else old)
            if k in c.reference:
                out.reference.setdefault(k, c.reference[k])
    return out

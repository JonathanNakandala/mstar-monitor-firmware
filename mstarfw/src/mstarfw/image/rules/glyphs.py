"""Rule `string-glyphs`: strings that use a character no font of the image has.

For every `mst-strings` partition and language column, each text of its own (aliases and empties are skipped) is
checked against the UNION of the code maps of all `tnof-font` partitions of the image: a character below U+0020 is
ignored, anything else must be in some font [I: the pairing of a language with a font is not recorded in the image, so
the union is the conservative test; `mstarfw strings coverage --font LANG=PART` checks one pairing]. One finding per
column, with the first missing characters. An image without strings or fonts (KTC, Cooler Master, Dough keep text in
the application) is skipped silently; one that cannot be parsed strictly gets an info finding. Opaque partitions are
never read.
"""

from __future__ import annotations

from mstarfw.codecs.resources import Font
from mstarfw.core.errors import MstarfwError
from mstarfw.formats import fontformats, langpack
from mstarfw.image.lint import Finding
from mstarfw.image.model import FirmwareImage
from mstarfw.image.rules import Context, Rule, register


def check(ctx: Context) -> list[Finding]:
    try:
        img = FirmwareImage.parse(ctx.data)
        codes: set[int] = set()
        fonts = 0
        for p in img.parts:
            if not p.opaque and p.content is not None and p.kind == "tnof-font":
                codes |= set(fontformats.code_map(Font.parse(p.content)))
                fonts += 1
        if not any(not p.opaque and p.content is not None and p.kind == "mst-strings" for p in img.parts):
            return []
        ss = langpack.string_set_of(img)
    except (MstarfwError, ValueError, KeyError) as e:
        return [Finding("info", "string-glyphs", f"glyph check skipped: {e}", "[I]")]
    except Exception:  # noqa: BLE001  strings/fonts the model cannot hold: the lint stays tolerant
        return [Finding("info", "string-glyphs", "glyph check skipped: strings or fonts could not be decoded", "[I]")]
    if not fonts or not ss.groups:
        return []
    out = []
    for g in ss.groups:
        for li, lang in enumerate(g.langs):
            bad, lost = 0, set()
            for sid in range(g.count()):
                if g.status(li, sid) != "literal":
                    continue
                miss = {ch for ch in g.resolve(li, sid) if ord(ch) >= 0x20 and ord(ch) not in codes}
                bad += bool(miss)
                lost |= miss
            if bad:
                sample = " ".join(f"{c}(U+{ord(c):04X})" for c in sorted(lost)[:12])
                out.append(Finding("warn", "string-glyphs", f"strings {ss.column(g, lang)}: {bad} text(s) use {len(lost)} character(s) "
                                   f"that no font of the image has: {sample}{' ...' if len(lost) > 12 else ''}", "[I]"))
    return out


register(Rule("string-glyphs", "warn", "A string that uses a character no font partition of the image has: the on-screen text would show a blank or fallback glyph.",
               "[I]", False, check))

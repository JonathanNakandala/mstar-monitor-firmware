"""Everything a menu picture is made of, from your own firmware file: the tables, the texts, the pictures and the fonts.

Reads an update file or a full dump of the Dell UP2718Q (firmware M2T102). Nothing is stored; the file is not changed.
"""

from __future__ import annotations

import copy
from pathlib import Path

from mstarfw.codecs.resources import BitmapContainer, Font, StringContainer
from mstarfw.image.model import FirmwareImage

from .canvas import five_bits
from .tables import Tables

LANGUAGES = ["English", "Spanish", "French", "German", "Portuguese", "Russian", "Chinese", "Japanese"]
CHINESE = 6
AS_ON_SCREEN = bytes(five_bits(v) for v in range(256))
FONT_PARTITIONS = (0x110, 0x111, 0x112, 0x120, 0x121, 0x122)
# Font number in a text record -> partition; Chinese has its own set.
FONTS = {3: 0x110, 4: 0x111, 5: 0x112}
FONTS_CHINESE = {3: 0x120, 4: 0x121, 5: 0x122}


class TextAndPictures:
    """Texts, pictures and fonts. `pictures` and `strings` are the partition numbers of the monitor at hand."""

    def __init__(self, image: FirmwareImage, pictures: int = 0x810, strings: int = 0x820) -> None:
        missing = [f"{p:04x}" for p in (pictures, strings, *FONT_PARTITIONS) if not image.has_part(p)]
        if missing:
            raise ValueError(f"this file has no partition {', '.join(missing)}")
        self.strings = StringContainer.parse(image.part(strings).content)
        self.pictures = BitmapContainer.parse(image.part(pictures).content)
        self.fonts = {p: Font.parse(image.part(p).content) for p in FONT_PARTITIONS}
        self._rgba: dict[int, tuple[bytes, int, int]] = {}

    def text(self, language: int, number: int) -> str | None:
        try:
            return self.strings.text(language, number)
        except IndexError:
            return None

    def font(self, number: int, language: int) -> Font:
        chosen = FONTS_CHINESE if language == CHINESE else FONTS
        font = self.fonts[chosen.get(number, chosen[5])]
        return font if font.glyphs else self.fonts[chosen[5]]

    def picture(self, index: int) -> tuple[bytes, int, int] | None:
        """(RGBA bytes, width, height)."""
        if index not in self._rgba:
            if index >= len(self.pictures.bitmaps):
                return None
            b = self.pictures.bitmaps[index]
            self._rgba[index] = (b.pixels_rgba().translate(AS_ON_SCREEN), b.width, b.height)
        return self._rgba[index]


class Resources(TextAndPictures):
    """The same plus the menu tables, which only the Dell UP2718Q has in this form."""

    def __init__(self, image: FirmwareImage) -> None:
        self.tables = Tables(image.app.content)
        super().__init__(image)
        self.source_sha256 = image.source_sha256

    @classmethod
    def read(cls, path: str | Path) -> Resources:
        return cls(FirmwareImage.read(path))

    def copy(self) -> Resources:
        """A copy to edit: tables and texts are new, pictures and fonts are shared."""
        new = copy.copy(self)
        new.tables = copy.deepcopy(self.tables)
        new.strings = copy.deepcopy(self.strings)
        return new

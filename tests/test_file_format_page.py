"""The main tables of docs/architecture/file-format.md agree with the constants and checksum functions of the code."""

import re
from pathlib import Path

from mstarfw import synthetic
from mstarfw.codecs import resources
from mstarfw.core import _pycontainers, containers
from mstarfw.core.checksums import crc16_partition, crc32_boot, sum16

PAGE = (Path(__file__).resolve().parents[1] / "docs" / "architecture" / "file-format.md").read_text()


def row(start: str) -> list[str]:
    """The cells of the first table row that begins with `start`."""
    line = next(line for line in PAGE.splitlines() if line.startswith(f"| {start}"))
    return [c.strip() for c in line.strip("|").split("|")]


def section(title: str) -> str:
    return PAGE.split(f"\n## {title}\n")[1].split("\n## ")[0]


def test_checksum_table() -> None:
    for name, function, digits in (("CRC-32", crc32_boot, 8), ("CRC-16", crc16_partition, 4), ("Byte sum", sum16, 4)):
        assert row(name)[2] == f"`0x{function(b'123456789'):0{digits}X}`", name


def test_layout_constants() -> None:
    table = section("Partition table")
    assert f"`{containers.TABLE_MAGIC.hex(' ').upper()}`" in table
    assert f"`P` + `{containers.TABLE_OFFSET_IN_PREFIX:#x}`" in table
    assert f"`P` + `{containers.PREFIX_LENGTH:#x}`" in table
    assert f"Flags: `{containers.FLAG_COMPRESSED}` compressed" in table
    assert f"`{containers.LOAD_ADDRESS:#x}`" in row("`+0x04`")[1]
    assert all(f"`{load:#x}`" in row("`+0x04`")[1] for load in _pycontainers.LOAD_ADDRESSES)
    assert f"`0x{resources.FONT_TAG:08X}`" in section("Resources inside partitions")
    for number, name in resources.FMT_NAMES.items():  # the picture formats are on the page that this one links to
        assert f"| {number} | {name} |" in (Path(__file__).resolve().parents[1] / "docs" / "osd" / "pictures.md").read_text()


def test_descriptor_offsets_and_hex_view_match_the_builder() -> None:
    """The example's fixed places (not the sizes, which depend on the zlib version)."""
    data = synthetic.build_image({0x820: synthetic.make_strings()})
    image = containers.parse_image(data)
    words = re.findall(r"^\| `\+(0x[0-9A-F]+)`", section("Image descriptor"), re.MULTILINE)
    assert [int(w, 16) for w in words] == [4 * i for i in range(11)]
    assert image.desc[9] == image.descriptor_at and image.desc[8] == image.trailer_at
    example = section("A worked example")
    assert f"`D` = `{image.descriptor_at:#x}`" in example
    assert f"table at `{image.table_at:#x}`" in example
    assert f"`P` + `0x1147` = `0x{image.prefix + 0x1147:X}`" in example

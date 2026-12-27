"""The `cube` commands of __main__.py. Dry run unless --execute; `build` only reads and writes files."""

from pathlib import Path

from . import cube
from .link import Link, Stop

SECONDS_PER_MESSAGE = 0.19


def add_parsers(sub) -> None:
    top = sub.add_parser("cube", help="the 3D table: a built-in test, or a computed one")
    actions = top.add_subparsers(dest="action", required=True)
    test = actions.add_parser("test")
    test.add_argument("what", choices=["t1", "t2a", "t2b", "t4", "off"])
    send = actions.add_parser("send", help="a table file (29,664 bytes), then load it")
    send.add_argument("table", type=Path)
    send.add_argument("--compact", action="store_true", help="half as long; off by a quarter of an 8-bit step at most")
    send.add_argument("--no-load", action="store_true")
    use = actions.add_parser("use", help="load the table sent before")
    for command in (test, send, use):
        command.add_argument("--with-mode", action="store_true", help="also under the menu's Reference modes")
    actions.add_parser("status")
    make = actions.add_parser("build", help="a table file from a function or a .cube file")
    make.add_argument("out", type=Path)
    source = make.add_mutually_exclusive_group(required=True)
    source.add_argument("--cube", type=Path)
    source.add_argument("--function", help="module:function of [r, g, b] over PQ signal 0..1")
    source.add_argument("--identity", action="store_true")
    make.add_argument("--coding", choices=cube.lut3d.ENCODINGS, required=True, help="of the table's words; Dell UP2718Q: ycbcr601")
    make.add_argument("--order", default="012", help="which component each stored column holds")
    make.add_argument("--position", choices=cube.POSITIONS, required=True, help="what the values are where the table sits; on the Dell it is after the tone curve, which none of these describes")
    make.add_argument("--full-nits", type=float, help="the light of a full value, for gamma22 and linear")
    for command in (make, send):
        command.add_argument("--app", type=Path, default=cube.calblock.APP,
                             help="the decompressed application (stock's identity table)")


def leaves(sub):
    """Every parser that takes --execute."""
    for name, command in sub.choices.items():
        if name != "cube":
            yield command
            continue
        actions = next(a for a in command._actions if getattr(a, "choices", None) and a.dest == "action")
        yield from (c for n, c in actions.choices.items() if n != "build")


def writes(args) -> bool:
    return args.command == "cube" and args.action in ("test", "send", "use")


def stock_of(args) -> cube.Words:
    return cube.calblock.identity(args.app)


def describe(args) -> str:
    if args.action != "send":
        return "one message"
    words = cube.from_bytes(args.table.read_bytes())
    coding, data, pieces = cube.transfer(words, stock_of(args), args.compact)
    count = len(pieces) + 3
    return (f"CRC {cube.zlib.crc32(data):08x}, {len(data)} bytes as {'offsets' if coding else 'words'}: {count} messages, "
            f"about {count * SECONDS_PER_MESSAGE:.0f} s")


def build(args) -> int:
    try:
        function = (cube.from_cube(args.cube) if args.cube else cube.from_name(args.function) if args.function
                    else lambda rgb: rgb)
        words = cube.build(function, stock_of(args), args.coding, args.order, args.position, args.full_nits)
    except (Stop, cube.calblock.CalError, OSError) as e:
        print(f"STOPPED: {e}")
        return 1
    args.out.write_bytes(cube.to_bytes(words))
    print(f"{args.out}: {len(words)} entries; coding {args.coding}, order {args.order}, position {args.position}. "
          "The tone curve in front of the table is not allowed for: this is for tests, not for a calibration.")
    return 0


def run(args, link: Link) -> int:
    table = cube.Cube(link)
    if args.action == "status":
        print(table.status().text())
        print(table.stored().text())
        return 0
    if args.action == "send":
        print(table.send(cube.from_bytes(args.table.read_bytes()), stock_of(args), args.compact), "messages")
        if args.no_load:
            print(table.status().text())
            return 0
    what = args.what if args.action == "test" else "sent"
    table.select(what, args.with_mode)
    page = table.confirm(what)
    print(page.text())
    return 0 if what == "off" or page.reason == "applied" else 3

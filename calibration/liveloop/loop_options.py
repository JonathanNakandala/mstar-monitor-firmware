"""The options of the `loop` command that the model loop brought."""

from pathlib import Path

from . import record
from .loop import GREY_WEIGHT

HELD = ("six", "curve", "matched")


def add(parser) -> None:
    parser.add_argument("--grey-weight", type=float, default=GREY_WEIGHT, help="of a grey against a colour (default 12)")
    parser.add_argument("--hold", type=names, default=(), metavar="six,curve,matched",
                        help="switches set by message after every send; the data does not carry them")
    parser.add_argument("--hold-strength", type=int, choices=range(35, 51), metavar="35..50",
                        help="colour strength set the same way")
    parser.add_argument("--minutes", type=float, help="start no patch after this long; the best round stays")
    parser.add_argument("--check-seed", type=int, metavar="N",
                        help="the final check's colours of an earlier run (its log has the number); default: new ones")
    parser.add_argument("--resume", type=Path, metavar="FOLDER", help="go on from an earlier run's readings and tables")


def names(text: str) -> tuple[str, ...]:
    out = tuple(n for n in text.split(",") if n)
    if set(out) - set(HELD):
        raise ValueError(f"the switches are {', '.join(HELD)}")
    return out


def of(args) -> dict:
    """Arguments of `Loop`."""
    return {"grey_weight": args.grey_weight, "held": args.hold, "held_strength": args.hold_strength,
            "minutes": args.minutes, "check_seed": args.check_seed, "earlier": record.earlier(args.resume) if args.resume else None}


def describe(args) -> str:
    held = [*args.hold, *([f"strength {args.hold_strength}"] if args.hold_strength else [])]
    lines = [f"switches held by message: {', '.join(held) or 'none'}; greys weigh {args.grey_weight:g}"]
    if args.minutes:
        lines.append(f"no patch is started after {args.minutes:g} min")
    if args.resume:
        lines.append(f"goes on from {args.resume}")
    return "\n".join(lines)

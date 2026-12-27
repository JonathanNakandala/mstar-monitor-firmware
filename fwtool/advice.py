"""What fwtool says after it refuses a monitor or a menu it does not know: why, and how to get to the point of going on.

Words only. Nothing here lets a write through; a refusal stays one until the reader changes the data it names.
"""

ROUTES = """\
  3. Have more than one way back, each tried on this monitor: for example the HDMI cable and the USB cable.
     Read the whole chip over both and compare. Both can fail after a bad write; a chip programmer may then be
     the only way back."""

OTHER_MONITOR = f"""\
Writing has only been tested on the Dell UP2718Q. These images or this chip are not known to be from one, so fwtool stops here.
You can take it further yourself. A wrong write can leave the monitor dead, so first be confident:
  1. Pass all the tests, then write your own for your monitor: its chip, its flash map, what must never be written.
  2. Start your changed image in the emulator, and try there what you changed.
{ROUTES}
Then change the code to go on. WRITABLE in fwtool/identity.py and in mstarfw/image/flashplan.py lists the monitors that may be
written. Yours also needs a profile and a layout policy (mstarfw/src/mstarfw/data/profiles and data/layout_policy: its chip
and what may be written). The addresses in layout.py and the stages in ladder.py are the Dell's: check each one.
Keep the backup, the read-back and the other checks: they are what helps when something goes wrong."""

SIGNED = """\
This monitor checks a signature when it starts, so changed firmware would probably not start, however well it was tested (docs/signatures.md).
fwtool has no way round that. Reading, patching and running its firmware in the emulator still work."""


def unreviewed_menu(digest: str) -> str:
    return f"""\
This menu build is not on the list of reviewed ones, so the no-programmer route does not write it.
If you built it yourself, first be confident in it:
  1. Pass all the tests, and write your own for what you changed.
  2. Start the full image in the emulator: open every menu page, change inputs, go to standby and back.
{ROUTES}
Then add its digest to LINTED_BODIES in fwtool/ladder.py to go on. Any change to the menu gives a new digest:
  {digest}"""

"""When to take the power away, and how: one wording for every message and page.

What it rests on. Entered over HDMI, programming mode once outlived unplugging the mains while the HDMI cable stayed in:
a connected computer keeps part of the monitor supplied. So every cable comes out. The 30 seconds are a safe margin, not
a measured limit.
"""

UNPLUG = ("Switch the monitor off, unplug its mains cable, then every other cable (video and USB), wait 30 seconds, "
          "and plug everything in again")
AFTER_A_GOOD_WRITE = f"{UNPLUG}. The new content runs from then on."
STAYS_DARK = f"{UNPLUG}. That also ends programming mode. Do this only when no write is unfinished."
NEVER = ("Do NOT take the power away and do not press the power button: a write is not finished. The monitor still "
         "runs, and the flash may not start it again. Run `fwtool resume` first.")
CATCH_OVER_HDMI = ("To catch the monitor while it starts: only the mains cable comes out. The HDMI cable to the Linux "
                   "computer stays in. Start the command, then plug the mains in.")

# Inputs, windows and USB

The video inputs, picture windows and USB of the MStar MST9U4 scaler chip, as the Dell UP2718Q uses them. From plugging in to picture,
step by step: [From cable to picture](../architecture/signal-to-picture.md).

Registers of the receivers and capture: [registers of the inputs](register-reference/inputs.md).

## Video inputs

The Dell has two HDMI inputs, one DisplayPort and one mini DisplayPort, received by the chip itself.

| Input | What is known |
|---|---|
| DisplayPort | Four lanes at the "HBR2" rate (seen from a Mac) |
| HDMI | HDMI 2.0 class, not 2.1 (code) |
| HDR | PQ only: see [below](#what-the-monitor-tells-the-computer) |
| Colour formats | The firmware distinguishes RGB, 4:4:4, 4:2:2 and 4:2:0 (code); which it offers differs between HDMI and DisplayPort |
| Compressed video (DSC), HDMI 2.1 | Not seen in Dell's firmware |

## What the monitor tells the computer

A computer learns what a monitor can do from its [EDID](../glossary.md): sizes, refresh rates, colour and HDR support. A
source normally sends only what is listed there. The Dell UP2718Q holds **different descriptions for different states**:
per input, with Smart HDR on or off, for older DisplayPort versions, and for two windows.

| | DisplayPort, mini DisplayPort | HDMI 1 and 2 |
|---|---|---|
| Served by | The chip, loaded by the firmware | A small memory next to each connector (the part is inferred) |
| Comes from | A stored copy in the settings memory, or the firmware's built-in one if that is damaged | Written once from the firmware's built-in ones |
| When it changes | At every start, and when Smart HDR, PIP/PBP or the DisplayPort version change | Smart HDR and PBP choose between stored copies |
| 4K 60 Hz frame | A little shorter than usual video timing | The usual video timing |

* So changing the built-in descriptions in the firmware would not by itself change what HDMI advertises (code).
* HDR is listed only in the "Smart HDR on" versions: SDR, traditional HDR and PQ, no [HLG](../dell-up2718q/hlg.md), a peak
  of about 1,015 cd/m2, a frame average of 400 and a black level of 0.045.
* The stated refresh range is 29 to 86 Hz, but no FreeSync support is advertised.
* The frame difference matters for [low latency](latency.md#low-latency).

The DisplayPort description read from the test monitor matches the built-in one, apart from date, serial number and
checksums (seen).

**Other monitors**, from the descriptions built into their firmware (none read from a real unit; all of them under
[EDIDs](../monitors/edids.md)):

| Monitor | HDR listed | Stated peak |
|---|---|---|
| HP U28 4K HDR | PQ | 436 cd/m2 |
| LG 28MQ780 | PQ | 295 cd/m2 |
| Samsung Odyssey G5 | PQ | none stated |
| Dell S718QL (projector) | PQ | none stated |
| Dell UP3218K | none | |

No firmware looked at advertises HLG. The Cooler Master, KTC and Dough firmware mostly carries descriptions of other
products; their own sit in the input chip's program and are under [EDIDs](../monitors/edids.md).

## The Signal screen

The Custom menu's Signal screen shows what is arriving, which may differ from what the computer says it sends. It only
reads. Size, colour, range, depth and `PQ` were seen on the monitor with a computer connected; the rest has run in
the emulator.

| Row | Meaning |
|---|---|
| Input | DisplayPort, mini DisplayPort, HDMI 1 or 2 |
| Size, Refresh | As measured by the chip |
| Colour, Range, Depth | How the monitor is decoding the signal: RGB or a brightness-and-colour format, full or limited range, bits |
| Monitor HDR | Whether HDR processing is on, and PQ or HLG |
| Link | DisplayPort only: speed per lane and number of lanes |
| FreeSync | Whether the source says it is using it |

A row with nothing to report is left out.

## Two windows

The chip can show two inputs: a small picture inside the main one (PIP, two sizes, four corners) or side by side (PBP).
While this is on, stock greys out Aspect Ratio, automatic input selection and Smart HDR, and the faster
[sync methods](latency.md#how-the-output-follows-the-input) are not used.

Applying PIP or PBP **disconnects all four inputs for about 0.65 seconds** as far as the sources can tell (the "hot plug"
signal drops), so a computer may rearrange its windows. PBP with Smart HDR on also turns HDR off (both code).

**More than two?** The chip very likely can (inferred), but this project never showed it on any monitor. Dell's firmware
holds unfinished layouts for three and four windows that nothing selects. The details, other monitors and what trying it
would take: [Showing several inputs at once](windows.md).

## USB and sound

The USB ports belong to a separate hub chip, not to the scaler. The scaler's firmware tells it which computer gets the
keyboard and mouse: the one whose input is shown, as set under USB Selection. With one computer connected it is always
that one. With two, an input assigned to neither port probably leaves the keyboard and mouse connected to no computer
(inferred).

**USB Select Switch** (in PIP/PBP) does not pick a port. It changes whether USB follows the main window's input or the
small window's (code). The choice is not saved.

With the monitor switched off by its button, the USB ports are off as well, whatever "USB during Standby" says. Keeping them
on to charge a phone looks like a choice of the firmware, not a limit of the hardware (inferred).

In PIP/PBP the menu lets you pick which window the sound comes from. The menu has no volume control: the
firmware keeps the sound output at one fixed level and only mutes it ([Sound](picture-hardware.md#sound)).

## Control from the computer

The monitor accepts [DDC/CI](../glossary.md) messages over the video cable and over USB. A message that looks like a read
can be a write: see [Control from a computer](../dell-up2718q/control.md) before sending anything.

The Dell also has a tilt sensor, read by the small processor. It only turns the menu.

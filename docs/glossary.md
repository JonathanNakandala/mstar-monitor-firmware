# Glossary

Terms used in the firmware and hardware of monitors, from AEON to backlight zone.

| Term | Meaning |
|---|---|
| 3D colour table | A table that maps any input colour to any output colour, on a grid of points: [on the Dell](dell-up2718q/colour-table.md) |
| 8051 | An old, small 8-bit processor design; here it handles standby and buttons |
| ADC | A circuit that turns a voltage into a number |
| AEON R2 | The 32-bit main processor in these chips, related to OpenRISC |
| Application | The main firmware program, stored compressed in flash |
| AUX channel | The slow side channel of DisplayPort; it carries I2C messages |
| Backlight zone | A part of the backlight that can be dimmed on its own |
| Board profile | The emulator's description of one monitor's firmware |
| Cache | A small fast memory in a processor that holds copies of recently used data |
| Calling convention | The rules for how functions pass values and which registers they must keep |
| Character cell | A small fixed box holding one glyph; some menus are a grid of them |
| Clip | Everything above a limit is shown at the limit |
| Colour matrix | Nine numbers that mix red, green and blue: [Colour correction basics](chip/colour-basics.md) |
| Colour key | One colour in a picture layer that is shown as see-through |
| CRC-32 | A checksum: detects damage, gives no security |
| DDC/CI | The control messages a computer sends a monitor over the video cable or USB |
| De-gamma, gamma | Curves that turn signal values into amounts of light, and back |
| Decompiler | A program that turns machine code back into something like C |
| delta E 2000 | The same idea for SDR. About 1 is where the eye starts to notice |
| delta E ITP | How far a shown colour is from the wanted one, for HDR. About 1 is just visible, 5 is small, 20 is obvious |
| DMA | Hardware that copies memory without the processor doing it |
| DRAM | The main working memory. It is lost when power goes |
| Dump | A copy of everything on a memory chip |
| Duty | The share of the time an LED is on, which sets its brightness |
| EDID | The monitor's description of itself, read by the computer |
| eDP | The DisplayPort-based link used to connect many panels |
| EEPROM | A small memory for settings and calibration |
| Final table | A last curve for each of red, green and blue, for the white balance of one panel |
| Flash | The memory chip holding the firmware |
| Frame buffer | Memory holding a whole picture, so it can be shown later or differently timed |
| FreeSync, Adaptive-Sync | The panel refreshes when the source has a new frame, not at a fixed rate |
| Glyph | The drawing of one character in a font |
| Fuzzing | Feeding a program many random or altered inputs to find the ones that break it |
| GPIO | A general-purpose pin that software can set or read |
| Graphics plane | A picture layer the chip blends over the video; menus are drawn in it |
| Halo (blooming) | A glow around a bright object on black, from a backlight zone |
| HDR metadata | Figures an HDR source sends about how its content was made, such as its peak brightness |
| I2C | A slow two-wire bus between chips, also the DDC wires of a video cable |
| Instruction | One small step of a program, such as an add. [What each one does](chip/instruction-reference.md) |
| Interrupt | A signal that makes a processor stop, run a short handler and go back |
| ISP | "In-system programming": writing the flash through the chip, without removing it |
| Little-endian | The least significant byte of a number is stored first |
| Local dimming | A backlight split into zones that follow the picture |
| MStar | The maker of the scaler chips (later part of MediaTek) |
| OSD | On-screen display: the monitor's menus |
| Overscan | Enlarging a picture so that its edges fall off the screen |
| Overdrive | Driving a pixel harder for a moment so that it changes faster |
| Overlay | Something drawn on top of the video, such as a menu or a crosshair |
| Partition | A named block in flash |
| Patch recipe | One firmware change written down so that it can be rebuilt and tested |
| PIP, PBP | A second input as a small picture inside the first, or side by side |
| Primaries, gamut | The red, green and blue a screen or signal is built from, and the range of colours they span |
| Pipe | One of the scaler's paths; it captures and resizes one input |
| PQ, HLG | The two ways HDR video codes brightness |
| PWM | Switching a signal on and off fast, so that the on-time sets a level |
| Register | A small storage cell that controls hardware or holds a value in a processor |
| Roll-off | Highlights are compressed gradually towards the limit instead of being cut off |
| Scaler | The main chip of a monitor |
| SDR, HDR | Standard and high dynamic range |
| Sector | The smallest part of flash that can be erased: 4 KB here |
| Signature | A mark that only the maker can make, to prove that a file is unchanged: [Signature checking](signatures.md) |
| SPI | A serial bus between chips; the flash chip sits on one |
| SRAM | A small fast memory inside a chip |
| Stock | As the maker shipped it |
| Tone curve | A curve that fits the brightness range of the content to the screen |
| USB HID | The USB device class for small fixed-size reports, used by keyboards and by the monitor's hub bridge |
| VCP code | The number of one setting in DDC/CI |
| Watchdog | A timer that restarts a processor that has stopped responding |

For learning more about any of these: [References](references.md).

# Calibration stored in flash

> [!WARNING]
> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

[Live calibration](live-calibration.md) is lost at power-off. This stores the finished data in unused flash, so that the
monitor has it after every start, without a computer. It was measured with a Mac as the source; whether it holds as well
for others [has not been shown](live-calibration.md#what-the-readings-showed-about-the-source).

> **Stored on the test monitor.** The whole chip was read back and matched. After a power cycle all three
> modes looked right (by eye, not measured again). The rest of this page comes from the code and the emulator.

## What is stored

| Mode | Matrix, curves and switches | [3D table](colour-table.md) |
|---|---|---|
| Reference | Yes | Yes |
| Reference zoned | Yes | Yes |
| Pleasing | Yes | No: the installed build has no place for one |

It is data only. The start-up code, Dell's application, the menu code and the settings memory (EEPROM) are not changed.

There is room for two copies, 64 KB each, at `0xA30000` and `0xA40000`. A new version goes into the copy not in use, so
the old one stays usable while the new one is written.

## How the monitor uses it

```mermaid
flowchart TD
    START["Monitor starts: stock HDR"]
    READ["Menu code loads and reads both copies"]
    CHECK{"Whole, undamaged,<br/>made for this monitor<br/>and this firmware?"}
    USE["Newest good copy is ready"]
    STOCK["Modes work without calibration"]
    PICK["You choose a mode in the menu:<br/>its data is applied"]
    START --> READ --> CHECK
    CHECK -- yes --> USE --> PICK
    CHECK -- no --> STOCK
```

* Nothing changes until you choose one of the three modes. Stock HDR and SDR stay as they were.
* The 3D tables are tied to one monitor, because they were made from its own readings. Another unit would leave them out.
* After standby or a restart you choose the mode again, unless the data names [one to start in](#starting-in-a-mode).
* Data sent by live calibration goes before the stored data until it is dropped.

## Starting in a mode

For this firmware, waking from standby is a full start, so the choice of mode is forgotten each time. The stored data
can name a mode to start in. Changing that rewrites one sector (4 KB); the 3D tables stay. It works on the
monitor: with HDR on, it starts in Reference after a restart and after standby.

* The mode starts only if Smart HDR already has the setting it needs: Normal for the two Reference modes, Vivid for Pleasing.
  A start never changes Dell's own settings. After using Pleasing, choose Reference once by hand.
* It acts on HDR signals only. SDR stays as it was.
* It is left out in safe mode, so a start that fails does not repeat.
* Other menu rows, such as Response, still start at their defaults.

## If something is wrong with it

| Problem | What the monitor does (emulator) |
|---|---|
| The write was cut off | The part that makes the copy count is written last, so the copy is ignored |
| The main block is damaged | The copy is ignored |
| A 3D table is damaged | The matrices and curves are used, both 3D tables are left out |
| Both copies are good | The one with the higher number is used |

In all 13 cases tried, damaged, half-written, foreign and double copies, the monitor started and its menu worked.

## The tool

`fwtool calibration` puts the data into a copy of the flash image, or erases it again. It writes a file, not the monitor:
see [the flash tool](../tools/flash-tool.md). Writing that image is a flash write with
[its usual risks](../recovery.md), and the tool then accepts nothing but one whole calibration in one of the two places.

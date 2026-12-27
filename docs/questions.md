# Common questions

Whether a monitor is supported, what can be changed in its firmware, and what can go wrong: short answers with links.

## Your monitor

### Will this work on my monitor?

Reading its firmware file may, if it has an MStar chip of this kind: [what works on which monitor](support.md). Changed firmware has been
written to **one Dell UP2718Q** only, and the flash tool [refuses every other model](tools/flash-tool.md#the-tool-refuses-my-monitor).

### How do I find out whether it has this chip?

Get the maker's update file and run `poetry run mstarfw triage FILE`: [Identify the file](start-with-your-monitor.md#1-identify-the-file).
The brand does not tell you, because one maker can use chips of several others. Without a file, only a look at the board does: [A monitor, but no firmware
file](start-with-your-monitor.md#a-monitor-but-no-firmware-file).

### Is firmware included?

No. You bring your own copy: [the makers' pages](firmwares.md#the-makers-pages), and [where to put it](firmware-files.md).

### Could my monitor refuse changed firmware?

Yes. Some check a signature when they start, and then changed firmware would probably not start. [Who checks what](signatures.md), and how
to look at your own.

## Risk

### Can it break my monitor?

Reading and emulating a firmware file cannot. **Writing firmware can leave the monitor dead for good**, and some control messages change settings or
even flash: [Safety](safety.md).

### What can I try without risk?

Everything that works on files: look into a firmware, change a copy, run it in the emulator. Some of it needs neither a monitor nor a file:
[what works without one](start-with-your-monitor.md#without-a-monitor-or-a-firmware-file).

### Do I need a chip programmer?

The test monitor was written over USB without one. That was a risk, not a method to copy: nobody has shown that a monitor that no longer starts can be
brought back over a cable. A programmer writes the flash chip without the monitor's help, which makes it the dependable way back.
It was not tried here either. [Making flashing safe](recovery.md).

### Can I go back to stock?

On the Dell, yes, as long as it still starts. Pressing **Exit** within 30 seconds after power-on gives one stock start (seen); switching the custom menu off for
good is one small write (simulated). [Back to stock](tools/flash-tool.md#back-to-stock).

### Does it wear out the memory?

Not by flashing now and then. A script that changes a setting every minute is another matter: [How often can it be written?](chip/memory-wear.md)

### Does it end my warranty?

It may. What you find here comes [without any warranty](safety.md) too.

## The Dell with its own firmware

### Which settings should I use?

For the web, films and HDR on a Dell UP2718Q, without flashing anything: [Best settings without custom
firmware](dell-up2718q/best-settings.md).

## The custom firmware on the Dell

### Can I install it?

It is an experiment on one monitor, not something to install. [Custom firmware](dell-up2718q/custom-firmware.md) says what it is, and
[Building the menu](dell-up2718q/build-the-menu.md) how it is made.

### Which features were seen on a real monitor?

The Custom menu, the three HDR modes, their calibration, and reading and writing the flash over USB, among others. HLG, low latency, test patterns and
most fixes ran in the emulator only. The [full list](dell-up2718q/capabilities.md) gives a state for every feature.

### Does it survive a factory reset?

It should: the menu is in flash, and in the emulator a factory reset [wrote none](chip/memory-wear.md#the-flash-chip). That was not tried on
the monitor. A stock factory reset does erase the CAL1 and CAL2 calibrations: [What a reset touches](dell-up2718q/eeprom.md#what-a-reset-touches).

### Does it survive Dell's updater?

No. The updater would remove the loader, and the custom menu would stay in the chip unused (code, never run):
[The firmware updater](dell-up2718q/dell-software.md#the-firmware-updater).

### Does it remember what I choose in the Custom menu?

No. Only the HDR mode to start in can be stored: [Starting in a mode](dell-up2718q/stored-calibration.md#starting-in-a-mode).

### Can I calibrate without changing the firmware?

SDR on the Dell: yes, into its own CAL1 or CAL2 preset, with [Dell's program](dell-up2718q/dell-software.md#the-calibration-program) or with [the
tool here](tools/sdr-calibration.md), whose present version was tried on a simulated monitor only. Correcting HDR in the monitor needs the
[custom firmware](dell-up2718q/live-calibration.md).

## Using the tools

### Do I need Windows, a Mac or Linux?

The project is developed on a Mac with Apple silicon. A Linux container was tried once, and the emulator also builds on Windows 11:
[Setting up](setup.md). The program that shows calibration patches runs [on a Mac only](tools/calibration-on-a-mac.md#on-linux-or-windows).

### Can I control my monitor from a computer?

Often, with DDC/CI messages and an ordinary program. Keep to standard codes: some of the makers' own messages can change or erase something even when they are
called "get". [Control codes](control-codes/index.md#reading-is-safer-than-setting-not-harmless).

### Can I trust a result from the emulator?

It shows what the program does, not what the picture, the light or the electronics do: [Trust in the emulator](how/emulator-trust.md).

### Where can I ask?

This is published as a record, without support or a promise to answer. You can open an issue in the
[repository](https://github.com/JonathanNakandala/mstar-monitor-firmware/issues) about a mistake, or about a monitor that has this chip, but it may go
unanswered. Never attach firmware, dumps, serial numbers or keys. You are free to copy the project and go on by yourself.

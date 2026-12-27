# Firmwares looked at

The monitor firmware versions that were read, from Dell, KTC, Cooler Master, Samsung, LG, Dough and HP models with MStar scaler chips
(MST9U3, MST9U4, MST9U5), and where to get each from its maker. No firmware file is included here.

**Emulator** column: *boots* means the application reaches its main loop; *keys* and *menu* mean buttons and on-screen menu
work. More detail: [What it emulates](tools/emulator-coverage.md#which-monitors). **Flashing** is only done on the Dell
UP2718Q; whether another monitor could start changed firmware is under [Signature checking](signatures.md). Each monitor
has [a page](monitors/index.md) with hashes, parts and a best next step.

| Maker and model | Versions analysed | Chip | Emulator |
|---|---|---|---|
| Dell UP2718Q | M2T102 | MST9U4 | Menus, keys, both DisplayPorts and HDMI, standby, HDR, local dimming |
| Dell UP3218K | M2T102, M2T204 | MST9U4 | Menus, keys, DisplayPort plug-in, control messages. No HDR, standby processor not modelled |
| KTC M27P20P | M2720 2.0.3A | MST9U4 | Menus, keys, control messages, DisplayPort and HDMI signal. No HDR |
| Cooler Master GP27U | V1.45 | MST9U4 | Same as the KTC |
| Samsung Odyssey G5 LC34G55T | 1005.3, 1012.1 | MST9U4 | Firmware screens, source list, keys, HDMI select, control messages. No main settings menu or HDR |
| LG 28MQ780 | 3.03 | MST9U4 | Boots, remote-style keys, messages of its second processor. A computer's brightness question gets an empty reply. Menu does not open by a real button; no HDR |
| LG 27GP950 | 4.04 | MST9U4 | Boots with a work-around, messages of its second processor. No keys or menu |
| LG 27GL850 (first 2 MiB of the flash: the whole program, no settings) | V3.3 | MST9U5 | Starts, does not reach its [main loop](monitors/lg.md#in-the-emulator) |
| Dough Spectrum One | ES07D02, ES07D03 and ES07DC9 builds (13 images) | MST9U4 | Main menu, buttons, control messages, settings kept over a restart. No signal detection or HDR |
| HP U28 4K HDR | 1.0.4.0 | MST9U4 | Boots. No menus or keys. [Signature checked at start](signatures.md): reading only |
| Dell S718QL (projector) | M0R005, M0R006 | MST9U3 | Both boot. No menus or keys |
| Dell U2718Q | M2B102 | MST9U3 (inferred) | No board file. With a draft made from the file it reaches its main program, not the main loop: [step by step](examples/unknown-firmware.md) |

**Older chips are different.** The scaler update for the Dell XPS One 2720, an all-in-one PC, was looked at too. It is 384 KB of code for an 8051
only, with no AEON processor and no table of partitions (code). It ran to an idle loop in the emulator's 8051 part, with a few hardware answers made up. The chip is not named
in it; that it is an MStar comes from its update program (inferred). `mstarfw identify` calls such a file `raw-8051`. Little else on
this site applies to it.

The firmware tool reads the MStar update files above; how far is in [Features](features.md). Their layout is under
[The firmware file format](architecture/file-format.md). The project's file catalogue
(`firmware-library/`) also records some images for other chip makers (for example Realtek), which are not analysed.

## Getting a firmware file

1. Download the update package for your monitor from its maker: [the makers' pages](#the-makers-pages).
2. Check what you got:

   ```sh
   shasum -a 256 FILE                        # Linux: sha256sum FILE
   poetry run mstarfw identify FILE
   ```

3. Compare the hash with `firmware-library/FIRMWARE_SOURCES.md`, which lists the hashes of every analysed version and how
   to unpack each package. A different hash is not a fault: it may be a newer version.

4. Put it in `firmware-library/`: [where to put firmware files](firmware-files.md).

### The makers' pages

Only official pages, found and opened on 2026-12-27 unless the table says otherwise. No file was downloaded for this list, and no link leads
straight to one. Makers move and remove pages. **You need no update to read this site**, and an update for another model can ruin a monitor.

| Monitor | Page | Look for | Good to know |
|---|---|---|---|
| Dell UP2718Q | [Support page](https://www.dell.com/support/product-details/en-us/product/dell-up2718q-monitor/drivers), [package for Mac](https://www.dell.com/support/home/en-us/drivers/driversdetails?driverid=6r9jd), [for Windows](https://www.dell.com/support/home/en-us/drivers/driversdetails/?driverid=X5YJ8) | "Ultrasharp Calibration Solution", with the *Monitor Firmware Update Utility* inside. M2T102 | The version read here |
| Dell UP3218K | [Support page](https://www.dell.com/support/product-details/en-us/product/dell-up3218k-monitor/drivers), [package for Windows](https://www.dell.com/support/home/en-us/drivers/driversdetails?driverid=hdj6c) | "Firmware Update Package (M2T204)" | The package read here was the one for Mac. Its own page did not open |
| Dell S718QL | [Support page](https://www.dell.com/support/product-details/en-us/product/dell-s718ql-projector/drivers), [M0R005](https://www.dell.com/support/home/en-us/drivers/driversdetails?driverid=ntdcw), [M0R006](https://www.dell.com/support/home/en-us/drivers/driversdetails?driverid=rrwdh) | "Projector Firmware Upgrade Package" | Each holds a file read here. M0R006 is newer: the date in its package's name is 2019-04-08 |
| Dell U2718Q | [Support page](https://www.dell.com/support/product-details/en-us/product/dell-u2718q-monitor/drivers), [M2B102 for Windows](https://www.dell.com/support/home/en-us/drivers/driversdetails?driverid=dv984) | "U2718Q Firmware Update" | The version read here |
| KTC M27P20P | [Firmware list](https://shop.ktcplay.com/download_center/firmware/) (Chinese) | M27P20P in the list of models | The model is listed, but no version or file was seen. KTC's [page for the USA](https://us.ktcplay.com/pages/monitor-manuals-downloads) says that installing firmware yourself is not supported |
| Cooler Master GP27U | [Product page](https://www.coolermaster.com/en-global/products/tempest-gp27u.html) | "Firmware" under the downloads | No version is given. The GP27Q is another monitor with other firmware |
| Samsung LC34G55T | [Support page, Canada](https://www.samsung.com/ca/support/model.LC34G55TWWNXZA/) | "Upgrade File (USB type)" | Both versions read here are listed: 1012.1 and 1005.3 |
| LG 28MQ780 | [Support page](https://www.lg.com/us/support/product/lg-28MQ780-B.AUS) | - | **No firmware file is offered**, only programs and drivers |
| LG 27GP950 | [Support page](https://www.lg.com/us/support/product/lg-27GP950-B.AUS) | - | Same |
| LG 27GL850 | [Support page](https://www.lg.com/us/support/product/lg-27GL850-B.AUS) | - | Same |
| HP U28 4K HDR | [Support page](https://support.hp.com/us-en/product/hp-u28-4k-hdr-monitor/38228545) | Firmware among the software and drivers | The page did not answer when it was checked on 2026-12-27 |
| Dough Spectrum One | [Support page](https://dough.tech/pages/support) | - | No firmware there. The former download page is gone; a [copy from 2023](https://web.archive.org/web/20230811182459/https://intl.dough.tech/pages/downloads) was noted earlier and not opened again. See [the archive](other-work/index.md#a-firmware-rebuilt-from-assembly) |

Pages differ by country, and so may the files. If your model is missing on one, try the page of your own country.

Keep the file out of git. For a file you want to look into, see [inspecting a firmware](tools/inspecting.md); for a monitor
without a board profile, [adding a monitor](tools/add-monitor.md).

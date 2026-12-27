# Registers: Inputs: DisplayPort, HDMI, control messages and capture

Part of the [register reference](../register-reference.md), from the Dell UP2718Q's firmware. The reference explains the columns and how sure each word is.

> [!WARNING]
> **Knowing a register does not make it safe to write.** Some writes can damage hardware (the panel's power and clock,
> the LEDs, the fan), erase the flash chip or stop the monitor until mains power is removed. Never write a register on a
> real monitor because it is listed here. Reading a wrong address can also
> [hang the monitor](../registers.md#registers-that-are-dangerous-to-read).

The inputs as a whole: [Inputs, windows and USB](../inputs.md).

## DisplayPort and HDMI ports

Banks `0x0011`, `0x0012`, `0x0013`, `0x0017`, `0x0018`, `0x0019`, `0x001A`, `0x001B`, `0x001C`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x11C4` | `0xA0002388` | 0,2,4,6 | RW | DisplayPort receiver 0: bit 0 receiver on, bit 4 set for the one receiver that feeds the decoder. | Inferred | picture |
| `0x12C4` | `0xA0002588` | 0,2,4,6 | RW | DisplayPort receiver 1: the same as receiver 0 at 0x11C4. | Inferred | picture |
| `0x13C4` | `0xA0002788` | 0,2,4,6 | RW | DisplayPort receiver 2: the same as receiver 0 at 0x11C4. | Inferred | picture |
| `0x13C5` | `0xA0002789` |   | RW | Written by the analog adjustment of the receivers at start-up. | Inferred | ? |
| `0x1720` | `0xA0002E40` | 0-3 | RW | HDMI port 1 gate: bit 0 switches the port off when it is not used. | Emulator | picture |
| `0x1722` | `0xA0002E44` | 0-3 | RW | HDMI port 2 gate. | Emulator | picture |
| `0x1724` | `0xA0002E48` | 0-3 | W | Port gate of a third receiver that has no connector. | Inferred | picture |
| `0x1726` | `0xA0002E4C` | 0-3 | W | Port gate of a fourth receiver that has no connector. | Inferred | picture |
| `0x1804`–`0x1807` | `0xA0003008`–`0xA000300D` |   | RW | HDMI 2.0 status and control (SCDC) of port 1: an indirect access, with an address word, data and start bits. | Inferred | none known |
| `0x1808` | `0xA0003010` |   | R | Data read back from the SCDC registers of port 1. | Inferred | none known |
| `0x180E`–`0x180F` | `0xA000301C`–`0xA000301D` |   | RW | Port 1 event flags: read at 0x0E and acknowledged; pulses at 0x0F clear them. | Inferred | none known |
| `0x1904`–`0x1907` | `0xA0003208`–`0xA000320D` |   | RW | SCDC access of port 2. | Inferred | none known |
| `0x1908` | `0xA0003210` |   | R | Data read back from the SCDC registers of port 2. | Inferred | none known |
| `0x190E`–`0x190F` | `0xA000321C`–`0xA000321D` |   | RW | Port 2 event flags. | Inferred | none known |
| `0x1A04`–`0x1A07` | `0xA0003408`–`0xA000340D` |   | RW | SCDC access of a third port that has no connector. | Inferred | none known |
| `0x1A08` | `0xA0003410` |   | R | Data read back (third port). | Inferred | none known |
| `0x1A0E`–`0x1A0F` | `0xA000341C`–`0xA000341D` |   | RW | Event flags (third port). | Inferred | none known |
| `0x1B04`–`0x1B07` | `0xA0003608`–`0xA000360D` |   | RW | SCDC access of a fourth port that has no connector. | Inferred | none known |
| `0x1B08` | `0xA0003610` |   | R | Data read back (fourth port). | Inferred | none known |
| `0x1B0E`–`0x1B0F` | `0xA000361C`–`0xA000361D` |   | RW | Event flags (fourth port). | Inferred | none known |
| `0x1C01`<br>`0x1C41`<br>`0x1C81` | `0xA0003801`<br>`0xA0003881`<br>`0xA0003901` |   | W | Analog adjustment of the DisplayPort receivers at start-up, taking values from adjustment words stored in the chip. | Inferred | picture |

## DisplayPort receiver settings

Bank `0x0028`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x2860` | `0xA00050C0` | 7 | R | DisplayPort input: the source says it may vary the frame rate. The same at 0x2A60 and 0x2B60. | Inferred | none known |

## HDMI port switches

Banks `0x002F`, `0x0031`, `0x0035`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x2F40` | `0xA0005E80` | 3-5,7 | RW | HDMI port 1: switches for the EDID memory channel and hot plug (bits 3 to 5), and bit 7. | Inferred | picture |
| `0x3140` | `0xA0006280` | 3-5,7 | RW | The same switches for HDMI port 2. | Inferred | picture |
| `0x3540` | `0xA0006A80` | 3-5,7 | RW | The same switches for a fourth port with no connector. | Inferred | picture |

## Control messages and EDID memory

Bank `0x003E`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x3E00`–`0x3E01` | `0xA0007C00`–`0xA0007C01` |   | W | Control-message (DDC/CI) engine 6: received byte and byte to send. | Code | none known |
| `0x3E04`–`0x3E05` | `0xA0007C08`–`0xA0007C09` |   | W | Control-message engine 0: received byte and byte to send. | Code | none known |
| `0x3E06`–`0x3E07` | `0xA0007C0C`–`0xA0007C0D` |   | W | Control-message engine 1: received byte and byte to send. | Code | none known |
| `0x3E10`–`0x3E13` | `0xA0007C20`–`0xA0007C25` |   | R | Status byte of each engine. | Inferred | none known |
| `0x3E43` | `0xA0007C85` | 5 | RW | Writing bit 5 stores one byte into the EDID memory. | Emulator | **data** |
| `0x3E45`<br>`0x3E49`<br>`0x3E4D`<br>`0x3E58`<br>`0x3EA8` | `0xA0007C89`<br>`0xA0007C91`<br>`0xA0007C99`<br>`0xA0007CB0`<br>`0xA0007D50` | 5,7 | W | Switch each EDID port and the control-message block on (bit 7) and enable the port (bit 5). The five ports are at 0x3E45, 0x3E49, 0x3E4D, 0x3E58 and 0x3EA8. | Inferred | **data** |
| `0x3E4B`–`0x3E4C` | `0xA0007C95`–`0xA0007C98` |   | W | EDID memory: the address to write (0x4B) and the byte (0x4C). | Emulator | **data** |
| `0x3E7B` | `0xA0007CF5` | 5 | R | The byte write is still going on. | Emulator | none known |
| `0x3E96`–`0x3E9F` | `0xA0007D2C`–`0xA0007D3D` |   | RW | Start of a second buffer for each engine, probably for sending. | Inferred | **hang** |
| `0x3EA0`–`0x3EA1` | `0xA0007D40`–`0xA0007D41` |   | W | Control-message engine 3: received byte and byte to send. | Code | none known |
| `0x3EB6` | `0xA0007D6C` | 5 | R | Event flag of engine 3. | Inferred | none known |
| `0x3EBA`–`0x3EBD` | `0xA0007D74`–`0xA0007D79` |   | RW | Engine 3: the same as engine 6. | Inferred | **hang** |
| `0x3EBE`–`0x3EBF` | `0xA0007D7C`–`0xA0007D7D` |   | RW | Start of the first buffer for each engine, probably for receiving. | Inferred | **hang** |
| `0x3EC2` | `0xA0007D84` | 0-1 | R | Event flags of engines 6 and 0. | Inferred | none known |
| `0x3EC6`–`0x3EC9` | `0xA0007D8C`–`0xA0007D91` |   | RW | Engine 0: the same as engine 6. | Inferred | **hang** |
| `0x3ECA`–`0x3ECB` | `0xA0007D94`–`0xA0007D95` |   | RW | Start of the first buffer for each engine, probably for receiving. | Inferred | **hang** |
| `0x3ECC`–`0x3ECF` | `0xA0007D98`–`0xA0007D9D` |   | RW | Engine 1: the same as engine 6. | Inferred | **hang** |
| `0x3ED0`–`0x3ED1` | `0xA0007DA0`–`0xA0007DA1` |   | RW | Start of the first buffer for each engine, probably for receiving. | Inferred | **hang** |
| `0x3EE4`–`0x3EE7` | `0xA0007DC8`–`0xA0007DCD` |   | RW | Engine 6: its address setting and a control byte (bit 2 on, bits 3 to 5 written 1 to start a step, bits 6 and 7 stop flags). | Inferred | **hang** |
| `0x3EE8`–`0x3EE9` | `0xA0007DD0`–`0xA0007DD1` |   | RW | Start of the first buffer for each engine, probably for receiving. | Inferred | **hang** |
| `0x3EEB` | `0xA0007DD5` |   | W | EDID memory: which block of 128 bytes, and for which input, is being filled. | Emulator | picture |
| `0x3EF0` | `0xA0007DE0` | 0 | R | Event flag of engine 1. | Inferred | none known |

## Video input front end

Bank `0x1025`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x10250E`–`0x10250F` | `0xA0204A1C`–`0xA0204A1D` |   | W | Written when a video pipe is reset. | Inferred | picture |

## Input capture and measurement

Banks `0x1302`, `0x1303`, `0x1305`, `0x130B`, `0x130D`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x130204`–`0x130205` | `0xA0260408`–`0xA0260409` |   | RW | Source selection and enable of a capture block (the part that measures an input). Each input pipe has its own copy of the same layout. | Inferred | picture |
| `0x130206`–`0x130207` | `0xA026040C`–`0xA026040D` |   | RW | Sync and lock settings and status of the capture block. | Inferred | picture |
| `0x130208`–`0x13020B` | `0xA0260410`–`0xA0260415` |   | RW | Where the captured window starts, down and across. | Inferred | picture |
| `0x13020C`–`0x13020D` | `0xA0260418`–`0xA0260419` |   | RW | Height of the captured window. | Inferred | picture |
| `0x13020E`–`0x130212` | `0xA026041C`–`0xA0260424` |   | RW | Width of the captured window. | Inferred | picture |
| `0x130224`–`0x13022B` | `0xA0260448`–`0xA0260455` |   | R | Where the input's visible picture starts and ends, as measured. | Inferred | none known |
| `0x13023C`–`0x13023D` | `0xA0260478`–`0xA0260479` |   | R | Flags for a detected sync signal and its polarity; polled to wait for a new frame. | Inferred | none known |
| `0x13023E`–`0x13023F` | `0xA026047C`–`0xA026047D` |   | R | Measured number of lines per frame. | Inferred | none known |
| `0x130240`–`0x130241` | `0xA0260480`–`0xA0260481` | 15 | RW | Measured time of one input line; bit 7 of the high byte marks a finer measure. | Inferred | none known |
| `0x130242`–`0x130247` | `0xA0260484`–`0xA026048D` |   | RW | Capture settings chosen from the pixel format. | Inferred | picture |
| `0x130290` | `0xA0260520` |   | RW | Seven on/off switches per input, one rewritten all the time while locked. | Inferred | picture |
| `0x130304`<br>`0x130504`<br>`0x130B04`<br>`0x130D04` | `0xA0260608`<br>`0xA0260A08`<br>`0xA0261608`<br>`0xA0261A08` |   | W | A value taken from the kind of input that feeds this capture block. One in each of banks 0x1303, 0x1305, 0x130B and 0x130D. | Inferred | picture |

## DisplayPort receivers

Banks `0x1603`, `0x1604`, `0x160D`, `0x161E`, `0x1628`, `0x1630`. Which other monitors' firmware uses these banks is not recorded.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x16032E`–`0x16032F` | `0xA02C065C`–`0xA02C065D` |   | R | Link training result, read by the check that all lanes trained. | Inferred | none known |
| `0x160440`–`0x160441` | `0xA02C0880`–`0xA02C0881` |   | R | Link rate and number of lanes of DisplayPort input 0. | Inferred | none known |
| `0x160D40`–`0x160D41` | `0xA02C1A80`–`0xA02C1A81` |   | R | Link rate and number of lanes of DisplayPort input 1. | Inferred | none known |
| `0x161E08`–`0x161E0A` | `0xA02C3C10`–`0xA02C3C14` | 0-23 | R | DisplayPort input: the audio clock number M of the stream, used to work out the sample rate. | Inferred | none known |
| `0x161E0C`–`0x161E0E` | `0xA02C3C18`–`0xA02C3C1C` | 0-23 | R | DisplayPort input: the audio clock number N. | Inferred | none known |
| `0x161E19` | `0xA02C3C31` | 4 | R | DisplayPort input: the picture timing changed since the last acknowledge. | Inferred | none known |
| `0x161E1F` | `0xA02C3C3D` | 4 | RW | Acknowledges that change. | Emulator | none known |
| `0x161E2E`–`0x161E2F` | `0xA02C3C5C`–`0xA02C3C5D` |   | R | Link training status of the lanes. | Inferred | none known |
| `0x161E5C`–`0x161E5D` | `0xA02C3CB8`–`0xA02C3CB9` |   | R | DisplayPort input: stream attributes (colour format, depth, colour standard). | Inferred | none known |
| `0x161E60`–`0x161E62` | `0xA02C3CC0`–`0xA02C3CC4` | 0-23 | R | DisplayPort input: clock number M; the pixel clock is the link rate times M divided by N. | Inferred | none known |
| `0x161E64`–`0x161E66` | `0xA02C3CC8`–`0xA02C3CCC` | 0-23 | R | DisplayPort input: clock number N. | Inferred | none known |
| `0x161E68`–`0x161E6F` | `0xA02C3CD0`–`0xA02C3CDD` |   | R | DisplayPort input: four stream timing words; which are totals and which visible sizes was not traced. | Inferred | none known |
| `0x162810` | `0xA02C5020` | 0-3 | RW | Chooses which received packet the block shows (audio, HDR or product information). | Inferred | none known |
| `0x16281C` | `0xA02C5038` |   | R | Flag of the selected packet; 0 means it is there. | Inferred | none known |
| `0x16281F` | `0xA02C503D` |   | R | Audio channel count field of the packet (above 1 means 8 channels). | Inferred | none known |
| `0x162820`–`0x16283B` | `0xA02C5040`–`0xA02C5075` |   | R | Content of the selected packet. | Inferred | none known |
| `0x1630EE`–`0x1630EF` | `0xA02C61DC`–`0xA02C61DD` |   | W | Written when receiver events are switched on. | Inferred | none known |

## HDMI receivers

Banks `0x1704`, `0x1705`, `0x1710`, `0x1713`, `0x1732`, `0x1733`, `0x1739`. Firmware of these monitors uses at least one of these banks: Dell UP2718Q, KTC M27P20P, Cooler Master GP27U, Samsung G5, LG 28MQ780.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x17041C`–`0x17041E` | `0xA02E0838`–`0xA02E083C` |   | W | HDMI input 2: clears status flags of the signal receiver. | Inferred | none known |
| `0x17042B`<br>`0x17044C`–`0x17044D`<br>`0x170451`–`0x170453`<br>`0x170466`–`0x170467` | `0xA02E0855`<br>`0xA02E0898`–`0xA02E0899`<br>`0xA02E08A1`–`0xA02E08A5`<br>`0xA02E08CC`–`0xA02E08CD` |   | RW | HDMI input 2: one fixed set of analog receiver settings. | Inferred | picture |
| `0x17044A` | `0xA02E0894` | 2 | RW | HDMI input 2: receiver mode; bit 2 is cleared for normal HDMI. | Inferred | picture |
| `0x170464`–`0x170465` | `0xA02E08C8`–`0xA02E08C9` | 0-15 | RW | HDMI input 2: flags for clock events on each data lane (stable, changed). Writing a flag back clears it. | Inferred | none known |
| `0x170478`–`0x170479` | `0xA02E08F0`–`0xA02E08F1` | 0-15 | R | HDMI input 2: counter of the input clock, used to work out its frequency. | Inferred | none known |
| `0x1704B4` | `0xA02E0968` |   | RW | HDMI input 2: a setting chosen by the clock range of the source. | Inferred | picture |
| `0x1704B7` | `0xA02E096D` | 4 | RW | HDMI input 2: switched off or on together with the port gate 0x1722. | Emulator | picture |
| `0x1704C0`–`0x1704C5` | `0xA02E0980`–`0xA02E0989` |   | RW | HDMI input 2: settings that depend on the signal rate, one for each data lane. | Inferred | picture |
| `0x1704D6`–`0x1704D7` | `0xA02E09AC`–`0xA02E09AD` |   | RW | HDMI input 2: another setting that depends on the clock range. | Inferred | picture |
| `0x1704DC` | `0xA02E09B8` | 4-7 | RW | HDMI input 2: set with the receiver mode. | Inferred | picture |
| `0x1704DE`–`0x1704DF` | `0xA02E09BC`–`0xA02E09BD` |   | RW | HDMI input 2: settings that depend on the signal rate. | Inferred | picture |
| `0x1704E6`–`0x1704E9` | `0xA02E09CC`–`0xA02E09D1` |   | RW | HDMI input 2: four equaliser strengths, one for each lane (all the same). | Inferred | picture |
| `0x170508`–`0x170509` | `0xA02E0A10`–`0xA02E0A11` |   | RW | HDMI input 2: rate settings in the second receiver bank. | Inferred | picture |
| `0x170522`<br>`0x170524`–`0x170525`<br>`0x170584`–`0x170585`<br>`0x170588`<br>`0x17058A`–`0x17058B`<br>`0x170592`<br>`0x170594`–`0x170599` | `0xA02E0A44`<br>`0xA02E0A48`–`0xA02E0A49`<br>`0xA02E0B08`–`0xA02E0B09`<br>`0xA02E0B10`<br>`0xA02E0B14`–`0xA02E0B15`<br>`0xA02E0B24`<br>`0xA02E0B28`–`0xA02E0B31` |   | RW | HDMI input 2: the rest of those fixed analog settings, in the second bank. | Inferred | picture |
| `0x170560` | `0xA02E0AC0` | 3 | RW | HDMI input 2: the source sends its clock at 1/40 of the data rate (HDMI 2.0 above 340 MHz). | Inferred | none known |
| `0x170580`–`0x170583` | `0xA02E0B00`–`0xA02E0B05` | 1-3,6,7 | R | HDMI input 2: event flags such as no clock or clock changed; cleared by a pulse at 0x83. | Inferred | none known |
| `0x171030`–`0x171031` | `0xA02E2060`–`0xA02E2061` |   | R | Standby processor: status word of each HDMI decoder. | Inferred | none known |
| `0x171301` | `0xA02E2601` | 0 | W | HDMI input 2 decoder: on or off (bit 0). | Inferred | picture |
| `0x17130E`–`0x171312` | `0xA02E261C`–`0xA02E2624` |   | R | Not zero when a data lane carries a signal. | Inferred | none known |
| `0x171316` | `0xA02E262C` | 3 | RW | Reset pulse during recovery of the receiver. | Inferred | none known |
| `0x17132B` | `0xA02E2655` | 2 | W | Set before the reset pulses. | Inferred | none known |
| `0x171330`–`0x171331` | `0xA02E2660`–`0xA02E2661` | 0-15 | R | Decoder status word, tested when the receiver recovers and when it checks lock. | Inferred | none known |
| `0x17134E` | `0xA02E269C` |   | R | Read with the clock measurement; doubles the result when set. | Inferred | none known |
| `0x171362`–`0x171363` | `0xA02E26C4`–`0xA02E26C5` | 1,6 | R | Picture timing status (bit 6: stable) and a clear pulse. | Inferred | none known |
| `0x171364` | `0xA02E26C8` | 4-7 | RW | Records that the source says it uses AMD FreeSync over HDMI (bits 4 to 7 are 3 then, 1 otherwise). | Emulator | picture |
| `0x171366`–`0x171367` | `0xA02E26CC`–`0xA02E26CD` |   | R | Read to check that two paired receivers see the same signal. | Inferred | none known |
| `0x17137C`–`0x17137D` | `0xA02E26F8`–`0xA02E26F9` |   | W | Clear status flags. | Inferred | none known |
| `0x17137E` | `0xA02E26FC` | 4-5 | W | Cleared when the receiver is switched off. | Inferred | picture |
| `0x171381` | `0xA02E2701` |   | W | Reset pulse during recovery of the receiver. | Inferred | none known |
| `0x1713C6` | `0xA02E278C` | 0 | RW | Pulse to restart the recovery of the receiver. | Inferred | none known |
| `0x173202`–`0x173203` | `0xA02E6404`–`0xA02E6405` | 0-15 | RW | HDMI input 2: one flag for each kind of information packet received; writing ones clears them. | Inferred | none known |
| `0x173204`–`0x173205` | `0xA02E6408`–`0xA02E6409` | 5,14,15 | RW | HDMI input 2: more packet flags, such as an HDR information packet arrived. | Inferred | none known |
| `0x173208`–`0x173209` | `0xA02E6410`–`0xA02E6411` |   | RW | HDMI input 2: error and status flags, cleared by writing ones. | Inferred | none known |
| `0x173224`–`0x173228` | `0xA02E6448`–`0xA02E6450` |   | RW | HDMI input 2: two numbers that carry the audio clock (N and CTS). | Inferred | none known |
| `0x17322A`–`0x17322B` | `0xA02E6454`–`0xA02E6455` | 8-11 | R | HDMI input 2: the General Control Packet: a mute bit, and the colour depth. | Inferred | none known |
| `0x173280`–`0x17328C` | `0xA02E6500`–`0xA02E6518` |   | R | HDMI input 2: the video information packet (colour format, colour standard, range, video format number). | Inferred | none known |
| `0x17328E`–`0x173293` | `0xA02E651C`–`0xA02E6525` |   | R | HDMI input 2: start of the source product information packet; FreeSync over HDMI is recognised from it. | Inferred | none known |
| `0x1732A8` | `0xA02E6550` |   | R | HDMI input 2: first byte of the audio information packet. | Inferred | none known |
| `0x1732BF` | `0xA02E657D` | 0-7 | RW | HDMI input 2: clears stored packet content. | Inferred | none known |
| `0x1732C0`–`0x1732C8` | `0xA02E6580`–`0xA02E6590` |   | RW | HDMI input 2: interrupt clear and mask words of the packet block. | Inferred | none known |
| `0x1732CA`–`0x1732CB` | `0xA02E6594`–`0xA02E6595` | 0-13 | R | HDMI input 2: measured visible width. | Inferred | none known |
| `0x17334C`–`0x17334F` | `0xA02E6698`–`0xA02E669D` |   | RW | HDMI input 2: interrupt status, mask and clear for a second group of packets. | Inferred | none known |
| `0x173360`–`0x173365` | `0xA02E66C0`–`0xA02E66C9` |   | R | HDMI input 2: measured total and visible height and total width. | Inferred | none known |
| `0x1733A8`–`0x1733A9` | `0xA02E6750`–`0xA02E6751` | 0-1 | RW | HDMI input 2: a setting that depends on the clock range. | Inferred | picture |
| `0x1733C0`–`0x1733DD` | `0xA02E6780`–`0xA02E67B9` |   | R | HDMI input 2: the HDR information packet (curve type, colours, white point, brightness levels). | Inferred | none known |
| `0x173906`–`0x173909` | `0xA02E720C`–`0xA02E7211` |   | RW | Masks that switch on the receiver events. | Inferred | none known |
| `0x173910` | `0xA02E7220` | 0-1 | RW | Which HDMI receiver feeds the video decoder. | Inferred | picture |
| `0x173911` | `0xA02E7221` | 4-7 | RW | Which DisplayPort receiver is used; bit 7 is cleared for HDMI. | Inferred | picture |
| `0x173966` | `0xA02E72CC` | 3-6 | W | One enable bit for each receiver. | Inferred | picture |
| `0x173968`–`0x173969` | `0xA02E72D0`–`0xA02E72D1` |   | W | Clear pulse for status flags. | Inferred | none known |
| `0x17398B`<br>`0x1739E3`<br>`0x1739EB`<br>`0x1739F3` | `0xA02E7315`<br>`0xA02E73C5`<br>`0xA02E73D5`<br>`0xA02E73E5` |   | R | Status bytes read when receiver events are collected. | Inferred | none known |
| `0x173992`–`0x173993` | `0xA02E7324`–`0xA02E7325` |   | RW | Acknowledge receiver events. | Inferred | none known |
| `0x173994`–`0x173995` | `0xA02E7328`–`0xA02E7329` |   | RW | Event enable bytes, one for each pair of receivers. | Emulator | none known |
| `0x173996` | `0xA02E732C` | 0-2 | RW | Receiver selection, written together with 0x173910. | Inferred | picture |
| `0x17399C`–`0x17399E` | `0xA02E7338`–`0xA02E733C` |   | RW | Audio clock setting chosen by the sound's sample rate. | Inferred | none known |

## Looked at, not understood

The firmware's use of these was looked at, and what they do is still not known. Each line says only what was found, such as when the firmware touches them.

### DisplayPort and HDMI ports: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x1103`<br>`0x1203`<br>`0x1303` | `0xA0002205`<br>`0xA0002405`<br>`0xA0002605` | 6 | RW | Bit 6 set or cleared for each receiver. The same offset in banks 0x11, 0x12 and 0x13. | ? |
| `0x1172`<br>`0x1272`<br>`0x1372` | `0xA00022E4`<br>`0xA00024E4`<br>`0xA00026E4` | 0-1 | R | Two bits set around another write, with bit 4 of offset 0xCF. The same in banks 0x11, 0x12 and 0x13. | ? |
| `0x11A0` | `0xA0002340` |   | W | Written by one start-up routine. | ? |
| `0x11AD`<br>`0x12AD`<br>`0x13AD` | `0xA0002359`<br>`0xA0002559`<br>`0xA0002759` | 4 | W | Bit 4 set or cleared for each receiver. Banks 0x11, 0x12 and 0x13. | ? |
| `0x11AE`<br>`0x12AE`<br>`0x13AE`<br>`0x14AE` | `0xA000235C`<br>`0xA000255C`<br>`0xA000275C`<br>`0xA000295C` |   | W | Standby processor: a byte of the four DisplayPort receiver banks. | ? |
| `0x11C2`<br>`0x12C2`<br>`0x13C2` | `0xA0002384`<br>`0xA0002584`<br>`0xA0002784` |   | R | Status byte read for each receiver. Banks 0x11, 0x12 and 0x13. | none known |
| `0x11C5` | `0xA0002389` | 7 | RW | Bit 7 set or cleared; the standby processor also uses this byte. | ? |
| `0x12CF`<br>`0x13CF`<br>`0x11CF` | `0xA000259D`<br>`0xA000279D`<br>`0xA000239D` | 4 | W | Bit cleared then set around a write to offset 0x72, one bank for each receiver. | ? |
| `0x14E4`–`0x14E9` | `0xA00029C8`–`0xA00029D1` |   | RW | Written and read by standby code. | ? |
| `0x180A` | `0xA0003014` | 4-7 | RW | Bits cleared or set by one function. | ? |
| `0x190A` | `0xA0003214` | 4-7 | RW | Bits cleared or set by one function (port 2). | ? |
| `0x1A0A` | `0xA0003414` | 4-7 | W | Bits cleared or set by one function (third port). | ? |
| `0x1B0A` | `0xA0003614` | 4-7 | W | Bits cleared or set by one function (fourth port). | ? |

### DisplayPort receiver settings: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x28BE` | `0xA000517C` |   | RW | Written when each receiver port is set up. | ? |

### HDMI port switches: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x2F43` | `0xA0005E85` |   | RW | Written once when the port is set up. | ? |
| `0x3143` | `0xA0006285` |   | RW | Written once when the port is set up (port 2). | ? |
| `0x3543` | `0xA0006A85` |   | W | Written once for the fourth port. | ? |

### Control messages and EDID memory: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x3E1C`–`0x3E1F` | `0xA0007C38`–`0xA0007C3D` |   | W | A flag byte for each engine. | ? |
| `0x3E93`–`0x3E95` | `0xA0007D25`–`0xA0007D29` |   | RW | Small settings written once when the control-message block is set up. | **hang** |
| `0x3F17`<br>`0x3F55` | `0xA0007E2D`<br>`0xA0007EA9` |   | W | Written when the control-message block is set up. | none known |

### Video input front end: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x102150` | `0xA02042A0` | 4 | RW | A pulse for each HDMI receiver. | ? |
| `0x1025CF` | `0xA0204B9D` |   | W | Written when an input's front end is set up. | picture |

### Input capture and measurement: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x130220` | `0xA0260440` |   | RW | Read only. | none known |
| `0x130238`–`0x13023B` | `0xA0260470`–`0xA0260475` |   | RW | Input format, written with the colour format. | picture |
| `0x130380`–`0x130383`<br>`0x130580`–`0x130583`<br>`0x130B80`–`0x130B83`<br>`0x130D80`–`0x130D83` | `0xA0260700`–`0xA0260705`<br>`0xA0260B00`–`0xA0260B05`<br>`0xA0261700`–`0xA0261705`<br>`0xA0261B00`–`0xA0261B05` |   | RW | Read and written in runs. One in each of banks 0x1303, 0x1305, 0x130B and 0x130D. | ? |

### DisplayPort receivers: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x160863`<br>`0x1608F1`<br>`0x160D63`<br>`0x160DF1`<br>`0x160E63`<br>`0x160EF1`<br>`0x161063`<br>`0x1610F1`<br>`0x161263`<br>`0x1612F1`<br>`0x161363`<br>`0x1613F1`<br>`0x161563`<br>`0x1615F1`<br>`0x161763`<br>`0x1617F1`<br>`0x161C63`<br>`0x161CF1` | `0xA02C10C5`<br>`0xA02C11E1`<br>`0xA02C1AC5`<br>`0xA02C1BE1`<br>`0xA02C1CC5`<br>`0xA02C1DE1`<br>`0xA02C20C5`<br>`0xA02C21E1`<br>`0xA02C24C5`<br>`0xA02C25E1`<br>`0xA02C26C5`<br>`0xA02C27E1`<br>`0xA02C2AC5`<br>`0xA02C2BE1`<br>`0xA02C2EC5`<br>`0xA02C2FE1`<br>`0xA02C38C5`<br>`0xA02C39E1` |   | RW | Bytes of several receiver banks, written by one routine and never read. | ? |
| `0x161518` | `0xA02C2A30` |   | R | Read by the menu's resolution text and by a window source test. | none known |
| `0x161E5A` | `0xA02C3CB4` | 1-2 | R | Two flags read by the firmware. | none known |
| `0x161E70`–`0x161E75` | `0xA02C3CE0`–`0xA02C3CE9` |   | R | More stream timing words. | none known |
| `0x161EB2` | `0xA02C3D64` | 5-6 | R | A two-bit code. | none known |
| `0x162802`–`0x162803` | `0xA02C5004`–`0xA02C5005` |   | R | Read in every run with a source on this input. | none known |
| `0x162860` | `0xA02C50C0` | 1 | R | A flag read by the firmware. | none known |
| `0x163080`–`0x163084` | `0xA02C6100`–`0xA02C6108` |   | RW | Written by one start-up routine. | ? |

### HDMI receivers: not understood

| Register | Address | Bits | R/W | What is known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- |
| `0x171332` | `0xA02E2664` | 3 | RW | A bit set for each port. | ? |
| `0x1713B0`–`0x1713B3` | `0xA02E2760`–`0xA02E2765` |   | RW | Written and read back by a signal check. | none known |
| `0x173920`–`0x173921` | `0xA02E7240`–`0xA02E7241` |   | RW | Written as one of two values in emulator runs. | ? |
| `0x173930`–`0x173931` | `0xA02E7260`–`0xA02E7261` |   | RW | Written as one of two values in emulator runs. | ? |
| `0x173997` | `0xA02E732D` |   | W | Written once at start-up. | ? |
| `0x173B5F` | `0xA02E76BD` | 5,7 | W | Bits pulsed with the packet interrupt clear. The same offset in three more banks, one for each port. | ? |

## Copies this monitor does not use

The same code serves more ports or units than the Dell has. Some of these are still written at start-up, by code that sets all copies up alike. Their meaning is taken from the copy that is used.

| Register | Address | Bits | R/W | What it does | How known | A wrong write can harm |
| --- | --- | --- | --- | --- | --- | --- |
| `0x1403`<br>`0x1472`<br>`0x14C2`<br>`0x14CF` | `0xA0002805`<br>`0xA00028E4`<br>`0xA0002984`<br>`0xA000299D` |   | RW | Unused copy: The same offsets for a fourth receiver. | Inferred | none known |
| `0x130600`–`0x1306FF`<br>`0x130E00`–`0x130EFF`<br>`0x131000`–`0x1310FF`<br>`0x131200`–`0x1312FF` | `0xA0260C00`–`0xA0260DFD`<br>`0xA0261C00`–`0xA0261DFD`<br>`0xA0262000`–`0xA02621FD`<br>`0xA0262400`–`0xA02625FD` |   | RW | Unused copy: More capture blocks laid out like the one at 0x1302. | Inferred | none known |
| `0x161F08`–`0x1620B2` | `0xA02C3E10`–`0xA02C4164` |   | RW | Unused copy: The same stream attribute layout for two more receivers that have no connector on this monitor. | Inferred | none known |
| `0x162910`–`0x162A60` | `0xA02C5220`–`0xA02C54C0` |   | RW | Unused copy: The same packet block for two more receivers that have no connector. | Inferred | none known |
| `0x170600`–`0x1707FF` | `0xA02E0C00`–`0xA02E0FFD` |   | W | Unused copy: Receiver of HDMI input 3. The code can address it, but this monitor has no such input. | Inferred | none known |
| `0x170800`–`0x1709FF` | `0xA02E1000`–`0xA02E13FD` |   | W | Unused copy: Receiver of HDMI input 4: the same as input 3. | Inferred | none known |
| `0x173400`–`0x1735FF` | `0xA02E6800`–`0xA02E6BFD` |   | W | Unused copy: Packet banks of HDMI input 3, laid out like input 2. | Inferred | none known |
| `0x173600`–`0x1737FF` | `0xA02E6C00`–`0xA02E6FFD` |   | RW | Unused copy: Packet banks of HDMI input 4, laid out like input 2. | Inferred | none known |
